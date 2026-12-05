# Resultados da validação do protótipo

Executada em 2026-12-05 01:19 UTC.


## Cenário 1 · Recolha, qualidade e integração dos dados

| Requisito | Verificação | Resultado | Estado |
|---|---|---|---|
| RF01 | linhas de venda na base transacional = Data Warehouse + quarentena | 70539 = 70477 + 62 | cumprido |
| RF01 | unidades vendidas por modalidade | neutra: 28177, neutra (personalizada): 12138, pre-estampada: 30162 | informativo |
| RF02 | alterações capturadas (tabela/operação) | ajuste_inventario/I: 368, clube/I: 5, encomenda/D: 277, encomenda/I: 70140, inventario/I: 3603, inventario/U: 146430, jogador/I: 15, jogador/U: 1, linha_encomenda/D: 281, linha_encomenda/I: 70820, loja/I: 9, produto/I: 670, produto/U: 480 | informativo |
| RF02 | linhas de encomendas canceladas que continuam no Data Warehouse | 0 de 281 | cumprido |
| RF02 | preços diferentes entre a base transacional e a dim_produto | 0 de 648 | cumprido |
| RF03 | navegacao: Bronze = Silver + quarentena + duplicados | 1195337 = 1188050 + 992 + 6295; último registo 2026-12-04 23:58 UTC | cumprido |
| RF04 | mencoes: Bronze = Silver + quarentena + duplicados | 290099 = 289522 + 575 + 2; último registo 2026-12-04 23:57 UTC | cumprido |
| RF04 | menções associadas a pelo menos um clube ou jogador | 99.7% | informativo |
| RF05 | opiniões recolhidas por dia (últimos 7 dias) | 28/11: 5, 29/11: 2, 01/12: 3, 02/12: 3, 03/12: 4, 04/12: 1 | cumprido |
| RF06 | Google Trends: termos, horas e última hora | 20 termos, 30072 horas, até 2026-12-04 23:00 | cumprido |
| RF07 | artigos do catálogo oficial por época | 2023/24: 165, 2024/25: 165, 2025/26: 165, 2026/27: 173 | cumprido |
| RF08 | registos em quarentena por motivo | mencoes / data em falta: 575; navegacao / SKU inexistente: 992; vendas / quantidade inválida: 44; vendas / SKU inexistente: 18 | cumprido |
| RNF10 | corrigidos e quarentena por fonte (limite de aviso: 5%) | mencoes: 0.00% corrigidos, 0.20% quarentena; navegacao: 3.51% corrigidos, 0.08% quarentena; vendas: 0.30% corrigidos, 0.09% quarentena | cumprido |
| RNF10 | execuções com aviso de quarentena acima de 5% | 0 | informativo |
| RF09 | grafias nas tabelas de correspondência | clubes: 15, jogadores: 54, tamanhos: 8, termos Google Trends: 20 | informativo |
| RF09 | tamanhos distintos depois da normalização | 4 | cumprido |
| RF11 | ajustes de inventário por motivo (n.º, unidades) | furto: 118 (-183), erro de registo: 110 (+65), devolucao: 78 (+41), dano: 62 (-92) | cumprido |
| RF12 | linhas das dimensões e factos | dim_data: 1827, dim_hora: 24, dim_produto: 672, dim_loja: 27, dim_clube: 7, dim_jogador: 18, fact_vendas: 70477, fact_inventario: 2466753, fact_interesse_procura: 601440 | informativo |
| RF12 | histórico (SCD2) do Dinis Machado | Maximinense de 2023-07-01 a 2026-08-31; FC Lagares de 2026-09-01 a hoje | cumprido |
| RNF12 | tabelas e vistas por camada | bronze: 8, controlo: 2, gold: 31, silver: 17 | cumprido |
| RNF07 | nomes estampados e clientes por pseudonimizar na Bronze; dados da tabela cliente copiados | 0; 0 | cumprido |
| RNF09 | registos sem execução de origem válida | 0 | cumprido |
| RNF11 | execuções registadas por estado | a correr: 1, sucesso: 160 | cumprido |

## Cenário 2 · Acompanhamento hora a hora do interesse

| Requisito | Verificação | Resultado | Estado |
|---|---|---|---|
| RNF01 | duração do ciclo horário (corre ao minuto 5; limite de 60 minutos) | 8.3 s para 1 hora(s); alertas disponíveis cerca de 5 min após o fim da hora | cumprido |
| RF10 | sentimento por origem | menções / gerador / negativo: 44205; menções / gerador / neutro: 98829; menções / gerador / positivo: 140355; menções / modelo / negativo: 961; menções / modelo / neutro: 2010; menções / modelo / positivo: 3164; opiniões / modelo / negativo: 692; opiniões / modelo / neutro: 240; opiniões / modelo / positivo: 1493 | informativo |
| RF10 | menções: acordo entre o modelo e a etiqueta do gerador | 97.1% de 6135 | informativo |
| RF10 | opiniões: acordo entre o modelo e as estrelas | 81.5% de 2425 | informativo |
| RF13 | maior aceleração no último dia (crescimento; aceleração, em p.p.) | Maximinense neutra: +160.0%, +176.7; GD Porto D'Ave pre-estampada: +125.0%, +155.4; Emilianos FC pre-estampada: +85.2%, +103.4 | cumprido |
| RF14 | avaliações do índice composto nas últimas 24 h | 73 | cumprido |
| RF14/RF15 | alertas por tipo nos últimos 14 dias (abertos / total) | interesse_negativo: 0/7, oportunidade: 0/22, risco_rutura: 39/149, situacao_extraordinaria: 2/18 | cumprido |
| RF15 | situação extraordinária mais recente | FC Lagares: valor 19.05 (z ≥ 3.00), sinal interesse | cumprido |
| RNF14 | alertas de marketing novos por dia (média de 14 dias) | 3.4 | cumprido |
| RNF15 | alertas sem valor, limiar ou sinal de origem | 0 | cumprido |

## Cenário 3 · Planeamento de compras e de estampagem

| Requisito | Verificação | Resultado | Estado |
|---|---|---|---|
| RNF02 | duração do ciclo diário (começa à 01h00; limite 06h00) | 0.6 min | cumprido |
| RF16 | antecedência (dias) e correlação de cada sinal | Emilianos FC / google trends: 4 (0.655); Emilianos FC / pesquisas na loja online: 1 (0.856); Emilianos FC / redes sociais: 3 (0.603); FC Lagares / google trends: 4 (0.587); FC Lagares / pesquisas na loja online: 1 (0.821); FC Lagares / redes sociais: 3 (0.446); GD Figueiredo / google trends: 4 (0.469); GD Figueiredo / pesquisas na loja online: 2 (0.783); GD Figueiredo / redes sociais: 3 (0.497); GD Porto D'Ave / google trends: 4 (0.483); GD Porto D'Ave / pesquisas na loja online: 0 (0.793); GD Porto D'Ave / redes sociais: 3 (0.498); Maximinense / google trends: 4 (0.674); Maximinense / pesquisas na loja online: 1 (0.780); Maximinense / redes sociais: 3 (0.534) | cumprido |
| RF17/RNF15 | previsões: séries, valores, horizontes, sem intervalo de confiança | 10 séries, 40 valores, horizontes 1 a 4, 0 sem intervalo | cumprido |
| RF18 | modelos (WAPE, MAE, RMSE médios; n.º de séries em que foi escolhido) | holt_winters: 0.256, 8.8, 11.7, 4; sarimax: 0.257, 8.8, 11.5, 3; sarima: 0.258, 9.0, 12.0, 2; referencia: 0.285, 9.9, 13.0, 1 | cumprido |
| RF18 | WAPE médio do modelo escolhido face à referência sazonal | 0.242 vs 0.285 | cumprido |
| RF19 | alertas de rutura abertos por ação | Comprar: 10, Repor (armazém): 29 | informativo |
| RF20 | deadstock com a data de 15/04/2026 (alertas; unidades em excesso) | 37; 888 | cumprido |
| RF21 | recomendações de compra (artigos; unidades; fora dos lotes de 50) | 30; 1700; 0 | cumprido |
| RF22 | material de estampagem: pontos de encomenda calculados; abaixo do ponto | 56; 0 | cumprido |
| RF23 | recomendações bloqueadas com a data de 15/04/2026 | 160 de 160 | cumprido |

## Cenário 4 · Painéis e perfis de acesso

| Requisito | Verificação | Resultado | Estado |
|---|---|---|---|
| RF24/RF28 | painel de cristiano: secções; 2 botões de exportação | Previsão semanal, Alertas ativos, Recomendações de compra (2 a 4 semanas), Stock por local | cumprido |
| RNF03 | painel de cristiano: tempo de carregamento (limite 3 s) | 1.40 s | cumprido |
| RF25 | painel de bernardo: secções | Maior aceleração (últimas 24 h), Sentimento das menções e opiniões (7 dias), Google Trends e pesquisas no site, Funil de conversão (últimos 7 dias) | cumprido |
| RNF03 | painel de bernardo: tempo de carregamento (limite 3 s) | 1.23 s | cumprido |
| RF26 | painel de claudio: secções | Volume de negócios por canal e país (última semana), Progresso das metas do projeto | cumprido |
| RNF03 | painel de claudio: tempo de carregamento (limite 3 s) | 1.34 s | cumprido |
| RF27 | painel de diogo: secções | Material de estampagem | cumprido |
| RNF03 | painel de diogo: tempo de carregamento (limite 3 s) | 1.00 s | cumprido |
| RNF03 | consulta de disponibilidade de um artigo (limite 1 s) | 3 ms | cumprido |
| RNF08 | acessos (perfil × tabela) com a permissão esperada | 28 de 28 | cumprido |

## Cenário 5 · Falhas, repetição e volume

| Requisito | Verificação | Resultado | Estado |
|---|---|---|---|
| RNF04 | privilégios do utilizador de extração na base transacional | auditoria_alteracoes: SELECT | cumprido |
| RNF04 | duração da extração incremental (média; máximo) | 0.01 s; 0.01 s | informativo |
| RNF05 | Bronze antes e depois de repetir a extração desde o início | 141518 -> 141518 | cumprido |
| RNF05 | factos de dois dias antes e depois de os recarregar (linhas/soma) | ('185/185', '960/635', '7205/61417') -> ('185/185', '960/635', '7205/61417') | cumprido |
| RNF05 | factos depois de interromper a carga e de a repetir | ('185/185', '960/635', '7205/61417') -> ('185/185', '960/635', '7205/61417') | cumprido |
| RNF06 | débito do broker MQTT (QoS 1) | 20000 de 20000 mensagens, 6,193 msg/s (pico exigido: 2 M/dia ≈ 116 msg/s com um pico de 5× a média) | cumprido |
| RNF06 | débito da transformação na carga inicial | mencoes: 10,128 registos/s; navegacao: 25,190 registos/s | cumprido |

**49 verificações cumpridas, 0 não cumpridas.**
