"""
swagger_specs.py — Especificações Swagger para documentação das APIs

Define documentação reutilizável para endpoints usando Flasgger.
"""

# Especificações de endpoints de Ponto
PONTO_SPECS: dict[str, dict[str, object]] = {
    'api_ponto_get': {
        'summary': 'Listar registros de ponto',
        'description': 'Retorna todos os registros de ponto de um funcionário em um mês específico',
        'tags': ['Ponto'],
        'parameters': [
            {
                'name': 'funcionario_id',
                'in': 'query',
                'type': 'integer',
                'required': True,
                'description': 'ID do funcionário'
            },
            {
                'name': 'mes',
                'in': 'query',
                'type': 'integer',
                'required': False,
                'default': 'mês atual',
                'description': 'Mês (1-12)'
            },
            {
                'name': 'ano',
                'in': 'query',
                'type': 'integer',
                'required': False,
                'default': 'ano atual',
                'description': 'Ano (2024, 2025, etc)'
            }
        ],
        'responses': {
            '200': {
                'description': 'Sucesso. Lista de registros de ponto',
                'schema': {
                    'type': 'object',
                    'properties': {
                        'days': {
                            'type': 'array',
                            'items': {
                                'type': 'object',
                                'properties': {
                                    'data': {'type': 'string', 'format': 'date'},
                                    'entrada1': {'type': 'string', 'example': '09:00'},
                                    'saida1': {'type': 'string', 'example': '12:00'},
                                    'entrada2': {'type': 'string', 'example': '13:00'},
                                    'saida2': {'type': 'string', 'example': '18:00'},
                                    'total_min': {'type': 'integer', 'description': 'Total de minutos'},
                                    'extras_50_min': {'type': 'integer'},
                                    'extras_100_min': {'type': 'integer'},
                                    'faltas_min': {'type': 'integer'},
                                    'tolerancia_aplicada_min': {
                                        'type': 'object',
                                        'description': 'Minutos abatidos pela tolerância, sem alterar os totais oficiais',
                                        'properties': {
                                            'extras': {'type': 'integer'},
                                            'faltas': {'type': 'integer'},
                                        },
                                    }
                                }
                            }
                        },
                        'totais': {
                            'type': 'object',
                            'properties': {
                                'total': {'type': 'string', 'example': '160:30'},
                                'extras_50': {'type': 'string', 'example': '10:00'},
                                'extras_100': {'type': 'string', 'example': '00:00'},
                                'faltas': {'type': 'string', 'example': '00:00'}
                            }
                        },
                        'func_nome': {'type': 'string'},
                        'tipo_pagamento': {'type': 'string', 'enum': ['hora', 'mensal']}
                    }
                }
            },
            '400': {
                'description': 'Requisição inválida'
            },
            '401': {
                'description': 'Não autenticado'
            },
            '403': {
                'description': 'Sem permissão para acessar dados deste funcionário'
            }
        }
    },
    
    'api_ponto_post': {
        'summary': 'Criar/Atualizar registro de ponto',
        'description': 'Registra ou atualiza o ponto de um funcionário em uma data específica',
        'tags': ['Ponto'],
        'parameters': [
            {
                'name': 'body',
                'in': 'body',
                'required': True,
                'schema': {
                    'type': 'object',
                    'properties': {
                        'funcionario_id': {'type': 'integer', 'example': 1},
                        'data': {'type': 'string', 'format': 'date', 'example': '2025-04-20'},
                        'e1': {'type': 'string', 'example': '09:00'},
                        's1': {'type': 'string', 'example': '12:00'},
                        'e2': {'type': 'string', 'example': '13:00'},
                        's2': {'type': 'string', 'example': '18:00'},
                        'e3': {'type': 'string', 'example': ''},
                        's3': {'type': 'string', 'example': ''},
                        'falta_t1': {'type': 'boolean'},
                        'falta_t2': {'type': 'boolean'},
                        'falta_t3': {'type': 'boolean'},
                        'status_dia': {'type': 'string', 'enum': ['Trabalho', 'Férias', 'Atestado', 'Licença']},
                        'observacao': {'type': 'string'}
                    },
                    'required': ['funcionario_id', 'data']
                }
            }
        ],
        'responses': {
            '200': {
                'description': 'Registro salvo com sucesso',
                'schema': {
                    'type': 'object',
                    'properties': {
                        'ok': {'type': 'boolean'}
                    }
                }
            },
            '400': {
                'description': 'Dados inválidos (formato de hora incorreto, data inválida, etc)'
            },
            '401': {
                'description': 'Não autenticado'
            },
            '403': {
                'description': 'Sem permissão para registrar ponto deste funcionário'
            },
            '500': {
                'description': 'Erro interno do servidor'
            }
        }
    }
}

# Especificações para Funcionários
FUNCIONARIOS_SPECS: dict[str, dict[str, object]] = {
    'api_funcionarios_get': {
        'summary': 'Listar funcionários',
        'description': 'Retorna lista de funcionários. Apenas admins veem todos; usuários comuns veem apenas a si mesmos',
        'tags': ['Funcionários'],
        'parameters': [
            {
                'name': 'apenas_ativos',
                'in': 'query',
                'type': 'boolean',
                'required': False,
                'default': True,
                'description': 'Filtrar apenas funcionários ativos'
            }
        ],
        'responses': {
            '200': {
                'description': 'Lista de funcionários',
                'schema': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'id': {'type': 'integer'},
                            'nome': {'type': 'string'},
                            'cpf': {'type': 'string'},
                            'cargo': {'type': 'string'},
                            'departamento': {'type': 'string'},
                            'carga_horaria': {'type': 'number'},
                            'tipo_pagamento': {'type': 'string', 'enum': ['hora', 'mensal']},
                            'ativo': {'type': 'boolean'}
                        }
                    }
                }
            },
            '401': {
                'description': 'Não autenticado'
            }
        }
    }
}

# Especificações para Vales
VALES_SPECS: dict[str, dict[str, object]] = {
    'api_vales_get': {
        'summary': 'Listar vales',
        'description': 'Retorna lista de vales (transporte, refeição, etc)',
        'tags': ['Vales'],
        'parameters': [
            {
                'name': 'funcionario_id',
                'in': 'query',
                'type': 'integer',
                'required': False,
                'description': 'Filtrar por funcionário'
            },
            {
                'name': 'tipo',
                'in': 'query',
                'type': 'string',
                'required': False,
                'enum': ['transporte', 'refeicao', 'outro'],
                'description': 'Tipo de vale'
            }
        ],
        'responses': {
            '200': {
                'description': 'Lista de vales',
                'schema': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'id': {'type': 'integer'},
                            'funcionario_id': {'type': 'integer'},
                            'tipo': {'type': 'string'},
                            'valor': {'type': 'number'},
                            'mes': {'type': 'integer'},
                            'ano': {'type': 'integer'},
                            'observacao': {'type': 'string'}
                        }
                    }
                }
            },
            '401': {
                'description': 'Não autenticado'
            }
        }
    }
}

# Especificações para Relatórios
RELATORIOS_SPECS: dict[str, dict[str, object]] = {
    'api_relatorio_export': {
        'summary': 'Exportar relatório',
        'description': 'Exporta relatório de ponto em diferentes formatos (PDF, Excel)',
        'tags': ['Relatórios'],
        'parameters': [
            {
                'name': 'format',
                'in': 'query',
                'type': 'string',
                'required': True,
                'enum': ['pdf', 'xlsx', 'csv'],
                'description': 'Formato de export'
            },
            {
                'name': 'mes',
                'in': 'query',
                'type': 'integer',
                'required': True,
                'description': 'Mês (1-12)'
            },
            {
                'name': 'ano',
                'in': 'query',
                'type': 'integer',
                'required': True,
                'description': 'Ano'
            }
        ],
        'responses': {
            '200': {
                'description': 'Arquivo exportado',
                'schema': {
                    'type': 'file'
                }
            },
            '400': {
                'description': 'Parâmetros inválidos'
            },
            '401': {
                'description': 'Não autenticado'
            }
        }
    }
}

# Schema padrao de erro (T4) — reutilizado nas specs
API_ERROR_SCHEMA: dict[str, object] = {
    'type': 'object',
    'properties': {
        'ok': {'type': 'boolean', 'example': False},
        'error': {'type': 'string'},
        'message': {'type': 'string'},
        'detail': {'type': 'string'},
    },
}

# Especificações para Autenticação (T7 — Bearer + refresh)
AUTH_SPECS: dict[str, object] = {
    'login': {
        'summary': 'Fazer login (form HTML)',
        'description': 'Autentica usuário e cria sessão cookie (web/TWA)',
        'tags': ['Autenticação'],
        'parameters': [
            {
                'name': 'body',
                'in': 'body',
                'required': True,
                'schema': {
                    'type': 'object',
                    'properties': {
                        'username': {'type': 'string', 'example': 'admin'},
                        'senha': {'type': 'string', 'format': 'password'}
                    },
                    'required': ['username', 'senha']
                }
            }
        ],
        'responses': {
            '200': {
                'description': 'Login bem-sucedido. Cookie de sessão configurado'
            },
            '401': {
                'description': 'Credenciais inválidas'
            }
        }
    },
    'api_auth_login': {
        'summary': 'Login API (Bearer)',
        'description': (
            'Emite access_token (opaco, session_token) e refresh_token. '
            'Use Authorization: Bearer <access_token> nas APIs. '
            'Não substitui o login web por cookie.'
        ),
        'tags': ['Autenticação API'],
        'parameters': [
            {
                'name': 'body',
                'in': 'body',
                'required': True,
                'schema': {
                    'type': 'object',
                    'properties': {
                        'username': {'type': 'string', 'example': 'admin'},
                        'password': {'type': 'string', 'format': 'password'},
                        'client_name': {
                            'type': 'string',
                            'example': 'app-nativo',
                            'description': 'Identificador do cliente (aparece em Minhas sessões)',
                        },
                    },
                    'required': ['username', 'password'],
                },
            }
        ],
        'responses': {
            '200': {
                'description': 'Tokens emitidos',
                'schema': {
                    'type': 'object',
                    'properties': {
                        'ok': {'type': 'boolean'},
                        'access_token': {'type': 'string'},
                        'refresh_token': {'type': 'string'},
                        'token_type': {'type': 'string', 'example': 'Bearer'},
                        'expires_in': {'type': 'integer'},
                        'refresh_expires_in': {'type': 'integer'},
                        'user': {'type': 'object'},
                    },
                },
            },
            '401': {'description': 'Credenciais inválidas', 'schema': API_ERROR_SCHEMA},
        },
    },
    'api_auth_refresh': {
        'summary': 'Renovar tokens',
        'description': (
            'Rotaciona access e refresh. Reuso de refresh já revogado '
            'encerra a sessão inteira (detecção de roubo).'
        ),
        'tags': ['Autenticação API'],
        'parameters': [
            {
                'name': 'body',
                'in': 'body',
                'required': True,
                'schema': {
                    'type': 'object',
                    'properties': {
                        'refresh_token': {'type': 'string'},
                    },
                    'required': ['refresh_token'],
                },
            }
        ],
        'responses': {
            '200': {'description': 'Novos tokens'},
            '401': {'description': 'Refresh inválido', 'schema': API_ERROR_SCHEMA},
        },
    },
    'api_auth_logout': {
        'summary': 'Logout API',
        'description': 'Revoga sessão via Bearer e/ou refresh_token no body',
        'tags': ['Autenticação API'],
        'responses': {
            '200': {'description': 'Sessão revogada'},
        },
    },
    'api_auth_me': {
        'summary': 'Usuário autenticado',
        'description': 'Cookie ou Bearer',
        'tags': ['Autenticação API'],
        'security': [{'Bearer': []}],
        'responses': {
            '200': {'description': 'Dados do usuário'},
            '401': {'description': 'Não autenticado', 'schema': API_ERROR_SCHEMA},
        },
    },
    'logout': {
        'summary': 'Fazer logout',
        'description': 'Destrói a sessão do usuário',
        'tags': ['Autenticação'],
        'responses': {
            '200': {
                'description': 'Logout bem-sucedido'
            }
        }
    }
}

# Especificações para Dashboard
DASHBOARD_SPECS: dict[str, dict[str, object]] = {
    'api_dashboard_get': {
        'summary': 'Dados do Dashboard',
        'description': 'Retorna estatísticas resumidas para a página inicial',
        'tags': ['Dashboard'],
        'responses': {
            '200': {
                'description': 'Estatísticas do dashboard',
                'schema': {
                    'type': 'object',
                    'properties': {
                        'total_horas': {'type': 'number'},
                        'total_extras_50': {'type': 'number'},
                        'total_extras_100': {'type': 'number'},
                        'total_faltas': {'type': 'number'},
                        'numero_funcionarios': {'type': 'integer'},
                        'presenca_mes': {'type': 'number', 'description': 'Percentual de presença'}
                    }
                }
            },
            '401': {
                'description': 'Não autenticado'
            }
        }
    }
}
