param([string]$PythonEmbedding = '', [switch]$BaixarModelo)
$ErrorActionPreference = 'Stop'
$projetoMemoria = $PSScriptRoot
$appPythonMemoria = Join-Path $projetoMemoria '.venv\python.exe'      # o do instalador
if (-not (Test-Path -LiteralPath $appPythonMemoria)) { $appPythonMemoria = Join-Path $projetoMemoria '.venv\Scripts\python.exe' }
# Quem instalou guarda o ambiente na propria conta: a pasta do programa e trocada a cada versao.
$casaMemoria = $projetoMemoria
if (Test-Path -LiteralPath (Join-Path $projetoMemoria 'instalado')) { $casaMemoria = Join-Path $env:LOCALAPPDATA 'Jarvis' }
if (-not $PythonEmbedding) {
    $existenteMemoria = 'C:\EmbeddingGemma 2\.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $existenteMemoria) { $PythonEmbedding = $existenteMemoria }
    else {
        $ambienteMemoria = Join-Path $casaMemoria '.venv-memoria'
        & $appPythonMemoria -m venv $ambienteMemoria
        if ($LASTEXITCODE) { throw 'Falha ao criar o ambiente de memória.' }
        $PythonEmbedding = Join-Path $ambienteMemoria 'Scripts\python.exe'
        & $PythonEmbedding -m pip install torch --index-url https://download.pytorch.org/whl/cpu
        if ($LASTEXITCODE) { throw 'Falha ao instalar PyTorch CPU.' }
        & $PythonEmbedding -m pip install -r (Join-Path $projetoMemoria 'requirements-memoria.txt')
        if ($LASTEXITCODE) { throw 'Falha ao instalar as bibliotecas de embeddings.' }
        $BaixarModelo = $true
    }
}
if ($BaixarModelo) {
    & $PythonEmbedding -c 'from huggingface_hub import snapshot_download; snapshot_download("google/embeddinggemma-2")'
    if ($LASTEXITCODE) { throw 'Falha ao baixar o modelo oficial. Confira a conexão e o acesso ao repositório.' }
}
& $appPythonMemoria (Join-Path $projetoMemoria 'integrar-memoria.py') --python-embedding $PythonEmbedding
if ($LASTEXITCODE) { throw 'Falha ao integrar a memória.' }
