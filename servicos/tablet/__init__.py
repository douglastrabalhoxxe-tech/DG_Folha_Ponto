"""Unidades extraidas do servico do piloto de tablet/quiosque.

O pacote ``servicos.tablet`` reune modulos pequenos e coesos extraidos de
``servicos.tablet_piloto_service``. A fachada original permanece como ponto de
entrada publico e apenas reexporta os nomes extraidos.

O ``__init__`` nao importa submodulos de proposito: a importacao deve ocorrer
sob demanda para que ``servicos.tablet.sync`` possa referenciar a fachada
legada em tempo de chamanda sem criar ciclo de import.
"""
