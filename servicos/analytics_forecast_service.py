class AnalyticsForecastService:
    def listar_premissas(self):
        from servicos.analytics_service import listar_premissas_cenarios

        return listar_premissas_cenarios()

    def salvar_premissas(self, payload, usuario="system"):
        from servicos.analytics_service import salvar_premissas_cenarios

        premissas = salvar_premissas_cenarios(payload, usuario=usuario)
        return premissas
