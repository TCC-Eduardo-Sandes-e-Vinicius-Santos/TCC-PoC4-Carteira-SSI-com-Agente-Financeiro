// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title AuditLog da PoC4 (Épico 3: Auditoria)
/// @notice Trilha pública de acessos a atributos, só por hash (US11).
/// @dev    O evento de acesso (verificador, finalidade, nomes dos atributos, data e um sal
///         aleatório) fica no histórico local da carteira; aqui entra só o seu hash, enviado
///         pelo verificador depois de uma verificação bem-sucedida. Sem o sal, que só a
///         carteira tem, o hash não revela nada; com ele, o titular prova que o histórico
///         local não foi alterado (US03). Nenhum dado pessoal, nem o DID do titular (US17).
contract AuditLog {
    struct Record {
        address recorder;
        uint64 recordedAt;
    }

    mapping(bytes32 => Record) private _records;
    uint256 public count;

    event AccessRecorded(bytes32 indexed eventHash, address indexed recorder, uint64 recordedAt);

    error AlreadyRecorded();
    error EmptyHash();

    function record(bytes32 eventHash) external {
        if (eventHash == bytes32(0)) revert EmptyHash();
        if (_records[eventHash].recordedAt != 0) revert AlreadyRecorded();
        _records[eventHash] = Record({recorder: msg.sender, recordedAt: uint64(block.timestamp)});
        count += 1;
        emit AccessRecorded(eventHash, msg.sender, uint64(block.timestamp));
    }

    function recordOf(bytes32 eventHash) external view returns (address recorder, uint64 recordedAt) {
        Record storage r = _records[eventHash];
        return (r.recorder, r.recordedAt);
    }
}
