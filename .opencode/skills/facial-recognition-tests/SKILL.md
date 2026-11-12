---
name: facial-recognition-tests
description: Testa cadastro facial, comparação, prova de vida, confiança e erros com imagens e vetores sintéticos do DG Folha Ponto.
---
# Reconhecimento facial
## Objetivo
Testar decisões e recuperação sem biometria pessoal ou falsos atestados de acurácia.
## Quando utilizar
Em motor OpenCV, cadastro, reconhecimento, liveness e prova facial offline.
## Procedimento
Consulte primeiro recortes já medidos em 100%. Use imagens/vetores sintéticos e
cripto real; doubles só na inferência externa. Cubra limiares, ambiguidade,
imagem inválida, exceção, ocupação e liberação de slot. Isole caches/runtime.
## Segurança
Nunca abrir fotos pessoais ou chaveiros operacionais. ONNX reais somente lidos.
Não alterar limites de confiança para fazer um teste passar.
## Critérios de aceite
Identidade errada/ambígua recusada; erro não vaza identidade nem retém slot.
## Validações obrigatórias
Assertions de decisão, score, identidade e ausência de efeitos; branches no
recorte, Ruff/compileall e revisão. Não confundir doubles com validação biométrica.
