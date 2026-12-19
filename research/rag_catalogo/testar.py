from catalogo import load,resolve,flags,duplicate_concepts,prepare

data,index=load()
assert len(data["concepts"])==7
assert resolve("Leitura não repetível.",index)=="nonrepeatable_read"
assert flags({"catalog_key":"phantom_read"},"Leitura fantasma",index)
assert flags({"catalog_key":"phantom_read"},"Bloqueio múltiplo",index)
assert not flags({"catalog_key":"phantom_read"},"Leitura suja",index)
assert duplicate_concepts(["Leitura suja","Dirty read"],index)
f={"stem":{"enunciado":"Qual anomalia?","resposta_correta":"Leitura fantasma"},"specification":{"objeto_conhecimento":"Anomalias de isolamento em transações"}}
r=prepare(f,{"texto":"Fonte antiga"},data,index)
assert r["reference2"]["texto"].endswith("Fonte antiga")
assert r["catalog_key"]=="phantom_read"
assert len(r["reference2"]["texto"])<1800
try:
    prepare({**f,"specification":{"objeto_conhecimento":"Redes de computadores"}},{"texto":"Fonte"},data,index)
    raise AssertionError("tema não coberto foi aceito")
except ValueError:pass
print("OK: catálogo, aliases, rótulos inválidos, duplicidade conceitual, preservação de referência e recusa de domínio não coberto.")
