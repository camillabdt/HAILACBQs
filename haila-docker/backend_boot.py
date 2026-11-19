import sys,os
from pathlib import Path
# Mapeia somente caminhos do próprio projeto, preservando os relativos ao cwd backend.
host=os.getenv("HAILA_HOST_PROJECT_ROOT", "")
for key in ["HAILA_DISTRACTOR_MEMORY_DATASET"]:
    value=os.getenv(key)
    if value and host and Path(value).is_absolute():
        try:relative=Path(value).relative_to(host)
        except ValueError:raise RuntimeError(f"{key} aponta para fora do projeto. Configure um caminho montado antes de iniciar.")
        os.environ[key]=str(Path("/app")/relative)
sys.path.insert(0,'/app/backend')
import haila
haila.__path__=['/opt/haila-overlay',*haila.__path__]
import uvicorn
uvicorn.run('haila.api:app',host='0.0.0.0',port=8000,workers=1)
