@echo off 
echo === Tollbit - iniciando... === 
where python >nul 2>nul 
if errorlevel 1 ( 
  echo [ERRO] Python nao encontrado. Baixe em https://www.python.org/downloads/ 
  echo IMPORTANTE: marque a caixa "Add Python to PATH" na instalacao. 
  pause 
  exit /b 1 
) 
if not exist .venv ( 
  echo [1/3] Criando ambiente virtual... 
  python -m venv .venv 
) 
echo [2/3] Instalando dependencias... 
.venv\Scripts\python.exe -m pip install --upgrade pip -q 
.venv\Scripts\python.exe -m pip install -r requirements.txt -q 
echo [3/3] Iniciando servidor em http://127.0.0.1:8000 
start "" http://127.0.0.1:8000 
set TOLLBIT_DEMO_PAYMENTS=1
set TOLLBIT_SITE_URL=http://127.0.0.1:8000
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
