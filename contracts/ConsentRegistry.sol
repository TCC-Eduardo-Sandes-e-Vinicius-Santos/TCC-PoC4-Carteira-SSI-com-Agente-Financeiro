// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

interface IDIDOwnerConsent {
    function identityOwner(address identity) external view returns (address);
}

/// @title ConsentRegistry da PoC4 (Épico 3: Consentimento)
/// @notice Registro do hash de recibos de consentimento, com validade e revogação.
/// @dev    O recibo (atributos, finalidade, prazo) fica só na carteira do titular e com o
///         verificador; aqui vai apenas o hash. A autorização do titular é uma assinatura
///         EIP-712 feita fora da cadeia, e a transação é enviada por um *relayer*
///         (normalmente o verificador): assim o endereço do titular não é o remetente.
///         O DID do titular aparece como parâmetro (pseudônimo), nunca dado pessoal (US17).
///
///         - `register` aceita qualquer remetente, desde que a assinatura seja da chave que
///           hoje controla o DID do titular no DIDRegistry.
///         - `revoke` idem: assinatura de revogação do titular, enviada por qualquer conta.
///         - `isValid` exige: registrado, não revogado, no prazo, verificador certo e DID do
///           titular ainda ativo (DID desativado invalida todos os consentimentos).
contract ConsentRegistry {
    struct Entry {
        address holder; // endereço do DID do titular
        address verifier; // endereço do DID do verificador
        uint64 validUntil;
        uint64 registeredAt;
        uint64 revokedAt;
        bool revoked;
    }

    bytes32 public constant CONSENT_TYPEHASH = keccak256(
        "Consent(address holder,address verifier,bytes32 receiptHash,uint64 validUntil)"
    );
    bytes32 public constant REVOCATION_TYPEHASH = keccak256("Revocation(bytes32 receiptHash)");
    bytes32 public immutable DOMAIN_SEPARATOR;

    IDIDOwnerConsent public immutable dids;
    mapping(bytes32 => Entry) private _entries;

    event ConsentRegistered(bytes32 indexed receiptHash, address indexed verifier, uint64 validUntil);
    event ConsentRevoked(bytes32 indexed receiptHash);

    error AlreadyRegistered();
    error NotRegistered();
    error AlreadyRevoked();
    error InvalidSignature();
    error InvalidValidity();

    constructor(address didRegistry) {
        dids = IDIDOwnerConsent(didRegistry);
        DOMAIN_SEPARATOR = keccak256(
            abi.encode(
                keccak256(
                    "EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"
                ),
                keccak256("PoC4ConsentRegistry"),
                keccak256("1"),
                block.chainid,
                address(this)
            )
        );
    }

    function register(
        address holder,
        address verifier,
        bytes32 receiptHash,
        uint64 validUntil,
        bytes calldata signature
    ) external {
        if (_entries[receiptHash].holder != address(0)) revert AlreadyRegistered();
        if (validUntil <= block.timestamp) revert InvalidValidity();
        bytes32 structHash =
            keccak256(abi.encode(CONSENT_TYPEHASH, holder, verifier, receiptHash, validUntil));
        _checkHolder(holder, structHash, signature);
        _entries[receiptHash] = Entry({
            holder: holder,
            verifier: verifier,
            validUntil: validUntil,
            registeredAt: uint64(block.timestamp),
            revokedAt: 0,
            revoked: false
        });
        emit ConsentRegistered(receiptHash, verifier, validUntil);
    }

    function revoke(bytes32 receiptHash, bytes calldata signature) external {
        Entry storage e = _entries[receiptHash];
        if (e.holder == address(0)) revert NotRegistered();
        if (e.revoked) revert AlreadyRevoked();
        _checkHolder(e.holder, keccak256(abi.encode(REVOCATION_TYPEHASH, receiptHash)), signature);
        e.revoked = true;
        e.revokedAt = uint64(block.timestamp);
        emit ConsentRevoked(receiptHash);
    }

    function isValid(bytes32 receiptHash, address verifier) external view returns (bool) {
        Entry storage e = _entries[receiptHash];
        return e.holder != address(0) && !e.revoked && e.verifier == verifier
            && block.timestamp <= e.validUntil && dids.identityOwner(e.holder) != address(0);
    }

    function statusOf(bytes32 receiptHash)
        external
        view
        returns (
            address holder,
            address verifier,
            uint64 validUntil,
            uint64 registeredAt,
            bool revoked,
            uint64 revokedAt
        )
    {
        Entry storage e = _entries[receiptHash];
        return (e.holder, e.verifier, e.validUntil, e.registeredAt, e.revoked, e.revokedAt);
    }

    function _checkHolder(address holder, bytes32 structHash, bytes calldata signature)
        private
        view
    {
        bytes32 digest = keccak256(abi.encodePacked("\x19\x01", DOMAIN_SEPARATOR, structHash));
        address signer = _recover(digest, signature);
        if (signer == address(0) || signer != dids.identityOwner(holder)) {
            revert InvalidSignature();
        }
    }

    function _recover(bytes32 digest, bytes calldata sig) private pure returns (address) {
        if (sig.length != 65) return address(0);
        bytes32 r = bytes32(sig[0:32]);
        bytes32 s = bytes32(sig[32:64]);
        uint8 v = uint8(sig[64]);
        if (v < 27) v += 27;
        // Rejeita assinaturas maleáveis (s na metade alta da ordem da curva).
        if (uint256(s) > 0x7FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF5D576E7357A4501DDFE92F46681B20A0) {
            return address(0);
        }
        if (v != 27 && v != 28) return address(0);
        return ecrecover(digest, v, r, s);
    }
}
