"""Reutiliza o proxy do front instalado, alterando só a interface de escuta."""
import http.server,os,runpy,sys
Original=http.server.ThreadingHTTPServer
class ContainerServer(Original):
 def __init__(self,address,handler,*args,**kwargs):
  super().__init__(('0.0.0.0',address[1]),handler,*args,**kwargs)
http.server.ThreadingHTTPServer=ContainerServer
script=os.getenv('HAILA_FRONT_SCRIPT','/app/frontend/server.py')
sys.argv=[script,'--port','4173','--backend',os.getenv('HAILA_API_URL','http://backend:8000')]
runpy.run_path(script,run_name='__main__')
