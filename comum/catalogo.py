"""Catálogo de referência do protótipo: clubes, jogadores, lojas e correspondência com
os termos reais usados para recolher o Google Trends.

Os clubes e jogadores são fictícios. Os termos reais servem apenas para obter perfis de
interesse realistas: os nomes reais nunca entram na base de dados.
"""

# clube_id, código SKU, nome, liga, país, termo real (Google Trends)
CLUBES = [
    (1, 'FCL', 'FC Lagares',     'LaLiga',          'Espanha',    'Real Madrid'),
    (2, 'MAX', 'Maximinense',    'Liga Portugal',   'Portugal',   'SC Braga'),
    (3, 'GDF', 'GD Figueiredo',  'Liga Portugal',   'Portugal',   'SL Benfica'),
    (4, 'EMI', 'Emilianos FC',   'Premier League',  'Inglaterra', 'Manchester City'),
    (5, 'PDA', "GD Porto D'Ave", 'Liga Portugal',   'Portugal',   'FC Porto'),
]

# jogador_id, nome, número, posição, clube_id atual, termo real
JOGADORES = [
    ('J-0107', 'Dinis Machado',     10, 'Avançado', 1, 'Kylian Mbappé'),
    ('J-0108', 'João Tomás',         7, 'Avançado', 1, 'Vinícius Júnior'),
    ('J-0109', 'Lourenço Martins',   5, 'Médio',    1, 'Jude Bellingham'),
    ('J-0201', 'Vasco Cota',        21, 'Avançado', 2, 'Ricardo Horta'),
    ('J-0202', 'Luis Maciel',        2, 'Defesa',   2, 'Víctor Gómez'),
    ('J-0203', 'João Leite',         8, 'Médio',    2, 'João Moutinho'),
    ('J-0301', 'Pedro Pereira',     25, 'Avançado', 3, 'Gianluca Prestianni'),
    ('J-0302', 'Diogo Pais',        18, 'Médio',    3, 'Leandro Barreiro'),
    ('J-0303', 'Diogo Garcia',      30, 'Defesa',   3, 'Nicolás Otamendi'),
    ('J-0401', 'Gonçalo Amaro',      9, 'Avançado', 4, 'Erling Haaland'),
    ('J-0402', 'Hugo Cunha',        47, 'Médio',    4, 'Phil Foden'),
    ('J-0403', 'Rodry Pereira',     16, 'Médio',    4, 'Rodri'),
    ('J-0501', 'Octávio Pita',      74, 'Defesa',   5, 'Francisco Moura'),
    ('J-0502', 'Diogo Carvalho',    99, 'Guarda-redes', 5, 'Diogo Costa'),
    ('J-0503', 'Tomás Ramalhete',   12, 'Defesa',   5, 'Zaidu Sanusi'),
]

# Transferência a meio da época (gera a segunda versão SCD tipo 2 da dim_jogador)
TRANSFERENCIAS = [
    # jogador_id, clube de origem, clube de destino, data
    ('J-0107', 2, 1, '2026-09-01'),
]

# loja_id, nome, canal, cidade, país, moeda
LOJAS = [
    (1, 'Loja de Lisboa',     'fisica',  'Lisboa',     'Portugal',    'EUR'),
    (2, 'Loja do Porto',      'fisica',  'Porto',      'Portugal',    'EUR'),
    (3, 'Loja de Madrid',     'fisica',  'Madrid',     'Espanha',     'EUR'),
    (4, 'Loja de Barcelona',  'fisica',  'Barcelona',  'Espanha',     'EUR'),
    (5, 'Loja de Londres',    'fisica',  'Londres',    'Reino Unido', 'GBP'),
    (6, 'Loja de Manchester', 'fisica',  'Manchester', 'Reino Unido', 'GBP'),
    (7, 'Loja de Milão',      'fisica',  'Milão',      'Itália',      'EUR'),
    (8, 'Loja de Munique',    'fisica',  'Munique',    'Alemanha',    'EUR'),
    (9, 'Armazém Central',    'armazem', 'Lisboa',     'Portugal',    'EUR'),
]
ARMAZEM = 9

# Cidades de entrega da loja online (cidade, país, peso relativo)
CIDADES_ONLINE = [
    ('Lisboa', 'Portugal', 10), ('Porto', 'Portugal', 7), ('Braga', 'Portugal', 4),
    ('Coimbra', 'Portugal', 2), ('Madrid', 'Espanha', 9), ('Barcelona', 'Espanha', 6),
    ('Sevilha', 'Espanha', 3), ('Londres', 'Reino Unido', 7), ('Manchester', 'Reino Unido', 4),
    ('Milão', 'Itália', 3), ('Roma', 'Itália', 2), ('Munique', 'Alemanha', 3),
    ('Berlim', 'Alemanha', 2), ('Paris', 'França', 4), ('Lyon', 'França', 1),
    ('Amesterdão', 'Países Baixos', 2), ('Zurique', 'Suíça', 1),
]

TAMANHOS = ['S', 'M', 'L', 'XL']
EQUIPAMENTOS = {'P': 'Principal', 'A': 'Alternativo'}
# Grafias alternativas usadas pelas fontes (corrigidas pelas tabelas de correspondência)
GRAFIAS_TAMANHO = {'Small': 'S', 'Medium': 'M', 'Large': 'L', 'Extra Large': 'XL', 's': 'S', 'm': 'M', 'l': 'L', 'xl': 'XL'}

EPOCAS = ['2023/24', '2024/25', '2025/26', '2026/27']
EPOCA_CORRENTE = '2026/27'

# Termo de referência incluído em todos os pedidos ao Google Trends (ponto 6.2)
TERMO_REFERENCIA = 'Real Madrid'


def epoca_de(data):
    """Época desportiva (1 de julho a 30 de junho) de uma data."""
    a = data.year if data.month >= 7 else data.year - 1
    return f'{a}/{str(a + 1)[2:]}'


def clube(clube_id):
    return next(c for c in CLUBES if c[0] == clube_id)


def grafias_clube(nome):
    """Formas alternativas de escrever o nome de um clube (para o RF09)."""
    base = nome.replace('GD ', '').replace('FC ', '').replace(' FC', '')
    g = {nome, nome.lower(), base, base.lower(), base.replace("'", ''), f'{base} FC', f'#{base.replace(" ", "").replace(chr(39), "")}'}
    return sorted(g)


def grafias_jogador(nome):
    partes = nome.split()
    g = {nome, nome.lower(), partes[-1], nome.replace(' ', ''), f'{partes[0][0]}. {partes[-1]}'}
    return sorted(g)
