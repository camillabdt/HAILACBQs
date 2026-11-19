"""Teste de hardware/carregamento e uma geração; não chama Groq nem Jev."""
import argparse,json,os
from pathlib import Path
from types import SimpleNamespace

def main():
    p=argparse.ArgumentParser();p.add_argument('--generate',action='store_true');a=p.parse_args()
    root=Path(__file__).resolve().parents[2]
    from .smollm3 import SmolLM3DistractorGenerator
    import torch
    device=SmolLM3DistractorGenerator.recursos(torch)
    print('Recursos aprovados. Device:',device,flush=True)
    if not a.generate:
        print('Nenhum peso foi carregado. Use --generate para testar uma geração.')
        return
    g=SmolLM3DistractorGenerator('HuggingFaceTB/SmolLM3-3B',root/'adapters/smollm3-haila-v3')
    g._load()
    raw,trace=g._amostra(SimpleNamespace(enunciado='Uma fila utiliza a política FIFO. Em que ordem os elementos são removidos?',resposta_correta='Na mesma ordem em que foram inseridos.'),1)
    destino=root/'runtime/smollm3-smoke.json';destino.parent.mkdir(exist_ok=True)
    destino.write_text(json.dumps({'resposta':raw,'rastro':trace,'semantica':'nao_avaliada'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(raw);print('Teste salvo em',destino)
if __name__=='__main__':main()
