import hashlib,json,os
from pathlib import Path
folder=Path('/app/models/smollm3-cpu');m=json.loads((folder/'manifesto.json').read_text())
if m['llama_commit']!='0a76757469ea94ad5f88d14e18cc7370b9931f99':raise SystemExit('Conversão exige outra revisão de llama.cpp.')
for name,key in [('base-Q4_K_M.gguf','base_gguf_sha256'),('adapter-F16.gguf','adapter_gguf_sha256')]:
 h=hashlib.sha256()
 with (folder/name).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 if h.hexdigest()!=m[key]:raise SystemExit('Modelo diverge do manifesto: '+name)
alias='haila-smollm3-'+m['base_gguf_sha256'][:12]
args=['llama-server','-m',str(folder/'base-Q4_K_M.gguf'),'--lora',str(folder/'adapter-F16.gguf'),'--lora-init-without-apply','--host','0.0.0.0','--port','8089','--alias',alias,'-c','4096','-np','1','-t','4','-tb','4','-ngl','0','--no-warmup']
os.execvp(args[0],args)
