"""Configuração operacional compartilhada pela API e pelo executor local."""

from .generator import slm_generator_from_env, stem_generator_from_env
from .jev import jev_evaluator_from_env
from .orchestrator import HailaOrchestrator
from .rag import rag_from_env
from .redflags import deterministic_analyzer_from_env


def generate_from_env(orchestrator: HailaOrchestrator, request_id: str) -> dict:
    """Executa a solicitação com os componentes escolhidos pelo ambiente."""
    return orchestrator.executar(
        request_id,
        rag_from_env(),
        stem_generator_from_env(),
        slm_generator_from_env(),
        deterministic_analyzer_from_env(),
        jev_evaluator_from_env(),
    )
