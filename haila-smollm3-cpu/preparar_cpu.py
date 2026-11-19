#!/usr/bin/env python3
"""Prepara GGUF Q4 e LoRA separados sem carregar pesos FP32 no HAILA."""
import argparse,hashlib,json,os,shutil,subprocess,sys,tarfile,urllib.request
from pathlib import Path
P=Path(__file__).resolve().parent
SHA='0a76757469ea94ad5f88d14e18cc7370b9931f99'
REV='a07cc9a04f16550a088caea529712d1d335b0ac1'
def run(args,**kw):print('+',*map(str,args),flush=True);subprocess.run(list(map(str,args)),check=True,**kw)
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--project',type=Path,default=Path.home()/'HAILA');a=ap.parse_args();root=a.project.expanduser().resolve()
 if not (root/'backend/haila/generator.py').is_file():raise SystemExit('Projeto HAILA não encontrado')
 if not shutil.which('g++'):raise SystemExit('Falta compilador C++. Instale: sudo apt install build-essential')
 model=root/'models/smollm3-cpu';work=root/'runtime/smollm3-cpu-tools';work.mkdir(parents=True,exist_ok=True);model.mkdir(parents=True,exist_ok=True)
 if not (model/'manifesto.json').exists() and shutil.disk_usage(root).free<18*1024**3:raise SystemExit('Reserve pelo menos 18 GiB livres em disco para a primeira conversão. Nenhum modelo foi baixado.')
 run([sys.executable,P/'instalar_cpu.py','--project',root])
 env=work/'venv';py=env/'bin/python';cmake=env/'bin/cmake'
 if not py.exists():run([sys.executable,'-m','venv',env])
 source=work/('llama.cpp-'+SHA)
 if not source.exists():
  archive=work/'llama-src.tar.gz';print('Baixando fonte fixada do llama.cpp',flush=True)
  urllib.request.urlretrieve('https://codeload.github.com/ggml-org/llama.cpp/tar.gz/'+SHA,archive)
  with tarfile.open(archive) as t:
   for member in t.getmembers():
    dest=(work/member.name).resolve()
    if not dest.is_relative_to(work.resolve()) or member.issym() or member.islnk():raise ValueError('Arquivo inesperado no fonte')
   t.extractall(work)
 run([py,'-m','pip','install','cmake','-r',source/'requirements/requirements-convert_hf_to_gguf.txt'])
 build=work/'build'
 run([cmake,'-S',source,'-B',build,'-DCMAKE_BUILD_TYPE=Release','-DGGML_NATIVE=ON','-DGGML_CUDA=OFF','-DLLAMA_CURL=OFF','-DLLAMA_BUILD_TESTS=OFF','-DLLAMA_BUILD_EXAMPLES=OFF','-DLLAMA_BUILD_SERVER=ON'])
 run([cmake,'--build',build,'--target','llama-server','llama-quantize','-j','2'])
 hf=work/'base-hf';adapter=root/'adapters/smollm3-haila-v3'
 if (model/'manifesto.json').exists():
  prior=json.loads((model/'manifesto.json').read_text())
  if prior['adapter_original_sha256']!=digest(adapter/'adapter_model.safetensors') or prior['base_revision']!=REV or prior['llama_commit']!=SHA:raise SystemExit('Conversão existente pertence a outra configuração. Preserve-a e use uma pasta separada para nova revisão.')
 download="from huggingface_hub import snapshot_download; snapshot_download(repo_id='HuggingFaceTB/SmolLM3-3B',revision="+repr(REV)+",local_dir="+repr(str(hf))+",allow_patterns=['*.json','*.safetensors','*.jinja','*.model'])"
 run([py,'-c',download])
 base=model/'base-F16.gguf';quant=model/'base-Q4_K_M.gguf';lora=model/'adapter-F16.gguf'
 if not quant.exists():
  if not base.exists():
   partial=base.with_suffix('.partial.gguf')
   run([py,source/'convert_hf_to_gguf.py',hf,'--outfile',partial,'--outtype','f16','--use-temp-file']);partial.replace(base)
  partial=quant.with_suffix('.partial.gguf')
  run([build/'bin/llama-quantize',base,partial,'Q4_K_M']);partial.replace(quant)
 if not lora.exists():
  partial=lora.with_suffix('.partial.gguf')
  run([py,source/'convert_lora_to_gguf.py',adapter,'--base',hf,'--outfile',partial,'--outtype','f16']);partial.replace(lora)
 for output in (quant,lora):
  with output.open('rb') as f:
   if f.read(4)!=b'GGUF':raise ValueError('Conversão não produziu GGUF')
 manifest={'modelo':'HuggingFaceTB/SmolLM3-3B','base_revision':REV,'llama_commit':SHA,'quantizacao':'Q4_K_M','lora':'F16','adapter_original_sha256':digest(adapter/'adapter_model.safetensors'),'base_gguf_sha256':digest(quant),'adapter_gguf_sha256':digest(lora),'server':str(build/'bin/llama-server'),'conversao_validada_por_inferencia':False}
 (model/'manifesto.json').write_text(json.dumps(manifest,indent=2));print('Conversão concluída. Agora execute iniciar_cpu.sh em um terminal separado.',flush=True)
if __name__=='__main__':main()
