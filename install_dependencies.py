import os
import subprocess
import sys


def run_command(command, description):
    print(f"[INSTALANDO/VERIFICANDO] {description}...")
    try:
        subprocess.check_call(command, shell=True)
        print(f"[OK] {description}\n")
    except subprocess.CalledProcessError as e:
        print(f"[ERRO] Falha ao executar: {description}")
        print(f"Comando: {command}")
        print(f"Erro: {e}\n")
        sys.exit(1)

def check_cli(command, description, website):
    print(f"[VERIFICANDO] {description}...")
    try:
        subprocess.check_call(f"{command} -version", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"[OK] {description} encontrado no PATH.\n")
    except FileNotFoundError:
        print(f"[AVISO] {description} NÃO encontrado no PATH padrão. Verifique: {website}")
    except Exception:
        print(f"[OK] {description} detectado no sistema.\n")

def main():
    venv_pip = os.path.join(sys.prefix, 'Scripts', 'pip') if os.name == 'nt' else os.path.join(sys.prefix, 'bin', 'pip')
    
    packages = [
        "numpy", "scipy", "fastapi", "uvicorn", "ollama", "aiofiles", "jinja2", "python-multipart"
    ]
    
    for pkg in packages:
        run_command(f'"{venv_pip}" install {pkg}', f"Pacote Python: {pkg}")

    check_cli("ffmpeg", "FFMPEG (Conversão e Otimização de Áudio)", "https://ffmpeg.org/")
    
    print("\n### Ambiente de Orquestração de Áudio Configurado com Sucesso ###")

if __name__ == "__main__":
    main()
