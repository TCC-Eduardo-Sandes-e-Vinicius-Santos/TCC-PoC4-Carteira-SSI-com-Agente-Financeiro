# Reproduz localmente os jobs do CI (.github/workflows/ci.yml) usando a imagem ssi-poc4:dev
$ErrorActionPreference = "Stop"
$img  = "ssi-poc4:dev"
$base = @("run", "--rm", "-v", "${PWD}:/app", "-w", "/app", $img)

function Passo($nome, [scriptblock]$cmd) {
    Write-Host "`n=== $nome ===" -ForegroundColor Cyan
    & $cmd
    if ($LASTEXITCODE -ne 0) { Write-Host "FALHOU: $nome" -ForegroundColor Red; exit 1 }
}

Passo "Build da imagem de testes" { docker compose --profile test build tests }

# Job: lint
Passo "ruff check"  { docker @base ruff check . }
Passo "ruff format" { docker @base ruff format --check . }

# Job: test
Passo "Testes dos épicos (cobertura mínima 80%)" {
    docker @base pytest -m "not llm" --ignore=tests/conformidade --cov=ssi_poc4 --cov-report=term-missing --cov-fail-under=80
}
Passo "Testes de conformidade (PPSI)" { docker @base pytest tests/conformidade -q }

# Job: security
Passo "pip-audit" {
    docker @base sh -c 'IGNORE=$(grep -vE "^\s*(#|$)" security/pip-audit-ignore.txt | awk "{print \"--ignore-vuln\", \$1}"); pip-audit -r requirements.txt --no-deps --disable-pip --progress-spinner off $IGNORE'
}
Passo "bandit" { docker @base bandit -q -r src app -lll }

# Job: docker
Passo "Validar docker-compose.yml" {
    docker compose config -q
    if ($LASTEXITCODE -eq 0) { docker compose --profile ia --profile test --profile setup config -q }
}
Passo "Build da imagem de execução" { docker build --target runtime -t ssi-poc4:ci . }
Passo "Smoke test (não-root e imports)" {
    $uid = docker run --rm ssi-poc4:ci id -u
    if ($uid -eq "0") { Write-Host "A imagem roda como root" -ForegroundColor Red; exit 1 }
    docker run --rm ssi-poc4:ci python -c "import web3, eth_account, cryptography, streamlit, chromadb, langchain_ollama; print('ok')"
}

Write-Host "`nTudo certo: o CI deve passar." -ForegroundColor Green