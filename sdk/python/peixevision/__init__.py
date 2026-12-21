"""PeixeVision SDK — identificação de espécies de peixes amazônicos por foto, offline.

    from peixevision import PeixeVision
    pv = PeixeVision("caminho/para/modelo")
    resultado = pv.identificar("foto.jpg")
"""
from .classificador import FORA_DO_ESCOPO, GENERO, IDENTIFICADO, INCERTO, Classificador, avaliar_qualidade
from .especies import BaseEspecies, hoje_local, situacao_defeso
from .sdk import PeixeVision, carregar_imagem, salvar_mapa

__version__ = "2.0.0"
__all__ = ["PeixeVision", "Classificador", "BaseEspecies", "situacao_defeso", "hoje_local", "avaliar_qualidade",
           "carregar_imagem", "salvar_mapa", "IDENTIFICADO", "INCERTO", "FORA_DO_ESCOPO", "GENERO", "__version__"]
