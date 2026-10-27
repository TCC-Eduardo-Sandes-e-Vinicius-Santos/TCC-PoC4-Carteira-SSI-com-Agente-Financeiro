// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title IssuerRegistry da PoC4 (Épico 2: Credenciais)
/// @notice Lista de emissores confiáveis (ex.: bancos), identificados pelo endereço do DID
///         `did:ethr`. Só o administrador (na PoC, quem implanta: papel de um regulador
///         simulado) inclui ou remove emissores.
/// @dev    Guarda apenas endereços e flags: nenhum dado pessoal, nem o nome do emissor (US17).
///         A confiança no emissor continua centralizada no administrador; isso é declarado
///         como limite da Provabilidade (README, Limitações).
contract IssuerRegistry {
    address public admin;
    mapping(address => bool) private _trusted;

    event IssuerAdded(address indexed issuer);
    event IssuerRemoved(address indexed issuer);
    event AdminTransferred(address indexed previousAdmin, address indexed newAdmin);

    error NotAdmin();
    error InvalidAddress();
    error AlreadyTrusted();
    error NotTrusted();

    constructor() {
        admin = msg.sender;
        emit AdminTransferred(address(0), msg.sender);
    }

    modifier onlyAdmin() {
        if (msg.sender != admin) revert NotAdmin();
        _;
    }

    /// @notice O emissor é identificado pelo endereço do seu DID (não pela chave atual),
    ///         para continuar confiável depois de uma rotação de chave no DIDRegistry.
    function addIssuer(address issuer) external onlyAdmin {
        if (issuer == address(0)) revert InvalidAddress();
        if (_trusted[issuer]) revert AlreadyTrusted();
        _trusted[issuer] = true;
        emit IssuerAdded(issuer);
    }

    function removeIssuer(address issuer) external onlyAdmin {
        if (!_trusted[issuer]) revert NotTrusted();
        _trusted[issuer] = false;
        emit IssuerRemoved(issuer);
    }

    function isTrusted(address issuer) external view returns (bool) {
        return _trusted[issuer];
    }

    function transferAdmin(address newAdmin) external onlyAdmin {
        if (newAdmin == address(0)) revert InvalidAddress();
        emit AdminTransferred(admin, newAdmin);
        admin = newAdmin;
    }
}
