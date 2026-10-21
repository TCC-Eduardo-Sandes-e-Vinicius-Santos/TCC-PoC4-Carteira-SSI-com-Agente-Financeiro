// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title DIDRegistry da PoC4 (Épico 1: Identidade)
/// @notice Registro de dono de DIDs `did:ethr` inspirado no ERC-1056, com operações
///         do dono sob atraso (timelock), recuperação social por guardiões e veto.
/// @dev    Guarda apenas endereços (pseudônimos), contadores, prazos e flags.
///         Nenhum dado pessoal é gravado (US17). Especificação: contracts/README.md.
///
///         Regras (README, seção "Especificação do DIDRegistry"):
///         1. Votos contados por guardião distinto e por (version, novo dono); voto repetido
///            reverte; qualquer mudança aplicada incrementa `version` e invalida votos e
///            operações pendentes.
///         2. Recuperação que atinge o limiar cancela as operações pendentes do dono, e novas
///            operações do dono revertem até ela ser executada ou vetada.
///         3. O dono não cancela a recuperação.
///         4. O dono não pode ser guardião de si mesmo; limiar entre 1 e o nº de guardiões.
///         5. Todo agendamento, veto, cancelamento e execução emite evento.
contract DIDRegistry {
    // ------------------------------------------------------------------ tipos
    enum OpKind {
        None,
        ChangeOwner,
        SetGuardians,
        Recovery
    }

    enum OpStatus {
        None,
        Pending,
        Executed,
        Cancelled
    }

    struct Operation {
        address identity;
        OpKind kind;
        OpStatus status;
        uint64 version; // versão da identidade no agendamento
        uint64 eta; // instante mínimo para executar
        address newOwner;
        uint8 newThreshold;
        address[] newGuardians;
    }

    struct Identity {
        address owner; // address(0) => o próprio endereço do DID (padrão ERC-1056)
        uint64 version;
        uint8 threshold;
        bool deactivated;
        address[] guardians;
        uint256 pendingOwnerChange;
        uint256 pendingGuardiansChange;
        uint256 pendingRecovery;
    }

    // ------------------------------------------------------------- constantes
    uint256 public constant MAX_GUARDIANS = 10;
    uint256 public immutable OWNER_DELAY;
    uint256 public immutable RECOVERY_DELAY;

    // ----------------------------------------------------------------- estado
    uint256 public operationCount;
    mapping(uint256 => Operation) private _ops;
    mapping(address => Identity) private _ids;
    /// @notice Bloco da última alteração de cada identidade (resolução por eventos, como no ERC-1056).
    mapping(address => uint256) public changed;

    // identidade => versão => guardião => candidato votado (um voto por guardião por versão)
    mapping(address => mapping(uint64 => mapping(address => address))) private _voteOf;
    // identidade => versão => candidato => nº de votos distintos
    mapping(address => mapping(uint64 => mapping(address => uint256))) private _votes;
    // operação => guardião => vetou
    mapping(uint256 => mapping(address => bool)) private _vetoed;
    mapping(uint256 => uint256) private _vetoes;

    // ----------------------------------------------------------------- eventos
    event OwnerChangeScheduled(
        address indexed identity, uint256 indexed opId, address newOwner, uint64 eta
    );
    event GuardiansChangeScheduled(
        address indexed identity, uint256 indexed opId, address[] guardians, uint8 threshold, uint64 eta
    );
    event RecoveryVoted(
        address indexed identity, address indexed guardian, address newOwner, uint256 votes
    );
    event RecoveryScheduled(
        address indexed identity, uint256 indexed opId, address newOwner, uint64 eta
    );
    event VetoVoted(uint256 indexed opId, address indexed guardian, uint256 votes);
    event OperationCancelled(address indexed identity, uint256 indexed opId);
    event OperationExecuted(address indexed identity, uint256 indexed opId);
    event DIDOwnerChanged(address indexed identity, address owner);
    event GuardiansChanged(address indexed identity, address[] guardians, uint8 threshold);
    event DIDDeactivated(address indexed identity);

    // ------------------------------------------------------------------ erros
    error NotOwner();
    error NotGuardian();
    error Deactivated();
    error InvalidAddress();
    error InvalidGuardians();
    error OwnerCannotBeGuardian();
    error AlreadyVoted();
    error RecoveryPending();
    error OperationPending();
    error OperationNotPending();
    error NotCancellable();
    error StaleOperation();
    error TooEarly(uint64 eta);

    constructor(uint256 ownerDelay, uint256 recoveryDelay) {
        OWNER_DELAY = ownerDelay;
        RECOVERY_DELAY = recoveryDelay;
    }

    // -------------------------------------------------------------- modifiers
    modifier active(address identity) {
        if (_ids[identity].deactivated) revert Deactivated();
        _;
    }

    modifier onlyOwner(address identity) {
        if (msg.sender != identityOwner(identity)) revert NotOwner();
        _;
    }

    modifier onlyGuardian(address identity) {
        if (!_isGuardian(_ids[identity], msg.sender)) revert NotGuardian();
        _;
    }

    // ------------------------------------------------------------------ leitura
    /// @notice Dono atual; o próprio endereço se nunca houve troca; address(0) se desativado.
    function identityOwner(address identity) public view returns (address) {
        Identity storage s = _ids[identity];
        if (s.deactivated) return address(0);
        return s.owner == address(0) ? identity : s.owner;
    }

    function getIdentity(address identity)
        external
        view
        returns (
            address owner,
            uint64 version,
            uint8 threshold,
            bool deactivated,
            address[] memory guardians,
            uint256 pendingOwnerChange,
            uint256 pendingGuardiansChange,
            uint256 pendingRecovery
        )
    {
        Identity storage s = _ids[identity];
        return (
            identityOwner(identity),
            s.version,
            s.threshold,
            s.deactivated,
            s.guardians,
            s.pendingOwnerChange,
            s.pendingGuardiansChange,
            s.pendingRecovery
        );
    }

    function getOperation(uint256 opId)
        external
        view
        returns (
            address identity,
            OpKind kind,
            OpStatus status,
            uint64 version,
            uint64 eta,
            address newOwner,
            address[] memory newGuardians,
            uint8 newThreshold
        )
    {
        Operation storage op = _ops[opId];
        return (
            op.identity, op.kind, op.status, op.version, op.eta, op.newOwner, op.newGuardians,
            op.newThreshold
        );
    }

    function isGuardian(address identity, address account) external view returns (bool) {
        return _isGuardian(_ids[identity], account);
    }

    /// @notice Votos válidos (versão atual) para trocar o dono de `identity` por `candidate`.
    function recoveryVotes(address identity, address candidate) external view returns (uint256) {
        return _votes[identity][_ids[identity].version][candidate];
    }

    function vetoVotes(uint256 opId) external view returns (uint256) {
        return _vetoes[opId];
    }

    // ------------------------------------------------- operações do dono (timelock)
    function scheduleChangeOwner(address identity, address newOwner)
        external
        active(identity)
        onlyOwner(identity)
        returns (uint256 opId)
    {
        Identity storage s = _ids[identity];
        if (s.pendingRecovery != 0) revert RecoveryPending();
        if (s.pendingOwnerChange != 0) revert OperationPending();
        if (newOwner == address(0) || newOwner == msg.sender) revert InvalidAddress();
        if (_isGuardian(s, newOwner)) revert OwnerCannotBeGuardian();

        opId = _newOperation(identity, OpKind.ChangeOwner, OWNER_DELAY);
        _ops[opId].newOwner = newOwner;
        s.pendingOwnerChange = opId;
        emit OwnerChangeScheduled(identity, opId, newOwner, _ops[opId].eta);
    }

    function scheduleSetGuardians(address identity, address[] calldata guardians, uint8 threshold)
        external
        active(identity)
        onlyOwner(identity)
        returns (uint256 opId)
    {
        Identity storage s = _ids[identity];
        if (s.pendingRecovery != 0) revert RecoveryPending();
        if (s.pendingGuardiansChange != 0) revert OperationPending();
        _validateGuardians(identity, msg.sender, guardians, threshold);

        opId = _newOperation(identity, OpKind.SetGuardians, OWNER_DELAY);
        Operation storage op = _ops[opId];
        op.newGuardians = guardians;
        op.newThreshold = threshold;
        s.pendingGuardiansChange = opId;
        emit GuardiansChangeScheduled(identity, opId, guardians, threshold, op.eta);
    }

    /// @notice O dono cancela uma operação própria pendente. Nunca a recuperação (regra 3).
    function cancel(uint256 opId) external {
        Operation storage op = _ops[opId];
        if (op.status != OpStatus.Pending) revert OperationNotPending();
        if (op.kind == OpKind.Recovery) revert NotCancellable();
        if (msg.sender != identityOwner(op.identity)) revert NotOwner();
        _cancel(opId);
    }

    /// @notice Encerra o DID de forma irreversível e imediata. Só o dono (US04, US20).
    function deactivate(address identity) external active(identity) onlyOwner(identity) {
        Identity storage s = _ids[identity];
        _cancelAllPending(identity);
        s.deactivated = true;
        s.version += 1;
        changed[identity] = block.number;
        emit DIDDeactivated(identity);
    }

    // ------------------------------------------------------- guardiões
    /// @notice Voto de um guardião para trocar o dono por `newOwner` (recuperação social).
    function voteRecovery(address identity, address newOwner)
        external
        active(identity)
        onlyGuardian(identity)
    {
        Identity storage s = _ids[identity];
        if (s.pendingRecovery != 0) revert RecoveryPending();
        if (newOwner == address(0) || newOwner == identityOwner(identity)) revert InvalidAddress();
        if (_isGuardian(s, newOwner)) revert OwnerCannotBeGuardian();

        uint64 v = s.version;
        if (_voteOf[identity][v][msg.sender] != address(0)) revert AlreadyVoted();
        _voteOf[identity][v][msg.sender] = newOwner;
        uint256 votes = ++_votes[identity][v][newOwner];
        emit RecoveryVoted(identity, msg.sender, newOwner, votes);

        if (votes >= s.threshold) {
            // Regra 2: a recuperação tem precedência sobre operações do dono.
            if (s.pendingOwnerChange != 0) _cancel(s.pendingOwnerChange);
            if (s.pendingGuardiansChange != 0) _cancel(s.pendingGuardiansChange);
            uint256 opId = _newOperation(identity, OpKind.Recovery, RECOVERY_DELAY);
            _ops[opId].newOwner = newOwner;
            s.pendingRecovery = opId;
            emit RecoveryScheduled(identity, opId, newOwner, _ops[opId].eta);
        }
    }

    /// @notice Voto de veto de um guardião; ao atingir o limiar, a operação é cancelada.
    function veto(uint256 opId) external {
        Operation storage op = _ops[opId];
        if (op.status != OpStatus.Pending) revert OperationNotPending();
        Identity storage s = _ids[op.identity];
        if (!_isGuardian(s, msg.sender)) revert NotGuardian();
        if (_vetoed[opId][msg.sender]) revert AlreadyVoted();
        _vetoed[opId][msg.sender] = true;
        uint256 votes = ++_vetoes[opId];
        emit VetoVoted(opId, msg.sender, votes);

        if (votes >= s.threshold) {
            address identity = op.identity;
            bool recovery = op.kind == OpKind.Recovery;
            _cancel(opId);
            if (recovery) {
                // Recuperação vetada: zera os votos (nova versão) para nova rodada.
                s.version += 1;
                changed[identity] = block.number;
            }
        }
    }

    // ------------------------------------------------------- execução
    /// @notice Aplica uma operação agendada após o atraso. Qualquer um pode chamar.
    function execute(uint256 opId) external {
        Operation storage op = _ops[opId];
        if (op.status != OpStatus.Pending) revert OperationNotPending();
        address identity = op.identity;
        Identity storage s = _ids[identity];
        if (s.deactivated) revert Deactivated();
        if (op.version != s.version) revert StaleOperation();
        if (block.timestamp < op.eta) revert TooEarly(op.eta);

        op.status = OpStatus.Executed;
        if (op.kind == OpKind.ChangeOwner || op.kind == OpKind.Recovery) {
            if (op.kind == OpKind.ChangeOwner) s.pendingOwnerChange = 0;
            else s.pendingRecovery = 0;
            s.owner = op.newOwner;
            emit OperationExecuted(identity, opId);
            emit DIDOwnerChanged(identity, op.newOwner);
        } else {
            s.pendingGuardiansChange = 0;
            s.guardians = op.newGuardians;
            s.threshold = op.newThreshold;
            emit OperationExecuted(identity, opId);
            emit GuardiansChanged(identity, op.newGuardians, op.newThreshold);
        }
        // Regra 1: mudança aplicada invalida votos e operações pendentes.
        _cancelAllPending(identity);
        s.version += 1;
        changed[identity] = block.number;
    }

    // ------------------------------------------------------- internas
    function _newOperation(address identity, OpKind kind, uint256 delay)
        private
        returns (uint256 opId)
    {
        opId = ++operationCount;
        Operation storage op = _ops[opId];
        op.identity = identity;
        op.kind = kind;
        op.status = OpStatus.Pending;
        op.version = _ids[identity].version;
        op.eta = uint64(block.timestamp + delay);
        changed[identity] = block.number;
    }

    function _cancel(uint256 opId) private {
        Operation storage op = _ops[opId];
        Identity storage s = _ids[op.identity];
        op.status = OpStatus.Cancelled;
        if (s.pendingOwnerChange == opId) s.pendingOwnerChange = 0;
        if (s.pendingGuardiansChange == opId) s.pendingGuardiansChange = 0;
        if (s.pendingRecovery == opId) s.pendingRecovery = 0;
        changed[op.identity] = block.number;
        emit OperationCancelled(op.identity, opId);
    }

    function _cancelAllPending(address identity) private {
        Identity storage s = _ids[identity];
        if (s.pendingOwnerChange != 0) _cancel(s.pendingOwnerChange);
        if (s.pendingGuardiansChange != 0) _cancel(s.pendingGuardiansChange);
        if (s.pendingRecovery != 0) _cancel(s.pendingRecovery);
    }

    function _isGuardian(Identity storage s, address account) private view returns (bool) {
        uint256 n = s.guardians.length;
        for (uint256 i = 0; i < n; i++) {
            if (s.guardians[i] == account) return true;
        }
        return false;
    }

    function _validateGuardians(
        address identity,
        address owner,
        address[] calldata guardians,
        uint8 threshold
    ) private pure {
        uint256 n = guardians.length;
        if (n > MAX_GUARDIANS) revert InvalidGuardians();
        // Sem guardiões, o limiar deve ser 0 (recuperação desligada).
        if (n == 0 ? threshold != 0 : (threshold == 0 || threshold > n)) revert InvalidGuardians();
        for (uint256 i = 0; i < n; i++) {
            address g = guardians[i];
            if (g == address(0)) revert InvalidAddress();
            // Regra 4: nem o dono atual nem a chave original do DID guardam a si mesmos.
            if (g == owner || g == identity) revert OwnerCannotBeGuardian();
            for (uint256 j = i + 1; j < n; j++) {
                if (guardians[j] == g) revert InvalidGuardians();
            }
        }
    }
}
