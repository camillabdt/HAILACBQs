import argparse,json,socket
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('modelo',choices=['smollm3','qwen']);p.add_argument('--ports',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parent.parent
if a.modelo=='smollm3':
 for name in ['models/smollm3-cpu/manifesto.json','models/smollm3-cpu/base-Q4_K_M.gguf','models/smollm3-cpu/adapter-F16.gguf','adapters/smollm3-haila-v3/adapter_model.safetensors','backend/haila/smollm3.py']:
  if not (root/name).is_file():raise SystemExit('Falta '+name+'. Conclua a preparação CPU antes de iniciar.')
 if 'HAILA_SMOLLM3_ENGINE' not in (root/'backend/haila/smollm3.py').read_text():raise SystemExit('O carregador SmolLM3 local não tem suporte ao engine CPU.')
else:
 for name in ['adapter_config.json','adapter_model.safetensors']:
  if not (root/'adapters/qwen-distratores-enade-poscomp'/name).is_file():raise SystemExit('Adapter Qwen incompleto: '+name)
if a.ports:
 for port in [4173,8000]:
  with socket.socket() as s:
   s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
   try:s.bind(('127.0.0.1',port))
   except OSError:raise SystemExit(f'Porta {port} ocupada. Pare o processo manual correspondente com Ctrl+C antes de usar Docker.')
