// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

interface IDIDOwner {
    function identityOwner(address identity) external view returns (address);
}

interface IIssuerTrust {
    function isTrusted(address issuer) external view returns (bool);
}

/// @title CredentialStatus da PoC4 (Épico 2: Credenciais)
/// @notice Âncora e revogação de credenciais verificáveis pelo hash.
/// @dev    Guarda só o hash da credencial (calculado sobre os digests com sal, nunca sobre
///         valores), o endereço do DID emissor, a chave que ancorou, prazos e a flag de
///         revogação. O titular não aparece aqui: o hash não identifica ninguém sem as
///         disclosures, que só o titular tem (US17).
///
///         - Só um emissor confiável (IssuerRegistry), agindo pela chave que hoje controla o
///           seu DID (DIDRegistry), ancora credenciais.
///         - A chave que ancorou fica registrada (`signer`): o verificador confere a
///           assinatura da credencial contra ela, o que mantém válidas as credenciais
///           antigas depois de uma rotação de chave do emissor.
///         - Revoga quem controla hoje o DID emissor, mesmo que o emissor tenha deixado de
///           ser confiável (precisa poder revogar o que emitiu).
contract CredentialStatus {
    struct Entry {
        address issuer; // endereço do DID emissor
        address signer; // chave que controlava o DID emissor na âncora
        uint64 anchoredAt;
        uint64 validUntil;
        uint64 revokedAt;
        bool revoked;
    }

    IIssuerTrust public immutable issuers;
    IDIDOwner public immutable dids;
    mapping(bytes32 => Entry) private _entries;

    event CredentialAnchored(bytes32 indexed credentialHash, address indexed issuer, uint64 validUntil);
    event CredentialRevoked(bytes32 indexed credentialHash, address indexed issuer);

    error NotTrustedIssuer();
    error NotIssuerController();
    error AlreadyAnchored();
    error NotAnchored();
    error AlreadyRevoked();
    error InvalidValidity();

    constructor(address issuerRegistry, address didRegistry) {
        issuers = IIssuerTrust(issuerRegistry);
        dids = IDIDOwner(didRegistry);
    }

    function anchor(address issuer, bytes32 credentialHash, uint64 validUntil) external {
        if (!issuers.isTrusted(issuer)) revert NotTrustedIssuer();
        if (dids.identityOwner(issuer) != msg.sender) revert NotIssuerController();
        if (_entries[credentialHash].issuer != address(0)) revert AlreadyAnchored();
        if (validUntil <= block.timestamp) revert InvalidValidity();
        _entries[credentialHash] = Entry({
            issuer: issuer,
            signer: msg.sender,
            anchoredAt: uint64(block.timestamp),
            validUntil: validUntil,
            revokedAt: 0,
            revoked: false
        });
        emit CredentialAnchored(credentialHash, issuer, validUntil);
    }

    function revoke(bytes32 credentialHash) external {
        Entry storage e = _entries[credentialHash];
        if (e.issuer == address(0)) revert NotAnchored();
        if (dids.identityOwner(e.issuer) != msg.sender) revert NotIssuerController();
        if (e.revoked) revert AlreadyRevoked();
        e.revoked = true;
        e.revokedAt = uint64(block.timestamp);
        emit CredentialRevoked(credentialHash, e.issuer);
    }

    function statusOf(bytes32 credentialHash)
        external
        view
        returns (
            address issuer,
            address signer,
            uint64 anchoredAt,
            uint64 validUntil,
            bool revoked,
            uint64 revokedAt
        )
    {
        Entry storage e = _entries[credentialHash];
        return (e.issuer, e.signer, e.anchoredAt, e.validUntil, e.revoked, e.revokedAt);
    }
}
