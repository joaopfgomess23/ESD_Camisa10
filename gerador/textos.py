"""Modelos de texto multilingues para as menções nas redes sociais e as opiniões de clientes."""
import random

MENCOES = {
    'positivo': {
        'pt': ['Que golo do {j}! Melhor camisola da época {h}', 'Grande exibição do {c} hoje {h}',
               '{j} está imparável, já encomendei a camisola {h}', 'Orgulho enorme neste {c} {h}',
               'Vitória brutal do {c}! {j} em grande {h}'],
        'es': ['¡Qué golazo de {j}! {h}', 'El {c} está jugando de maravilla {h}',
               'Ya tengo la camiseta de {j}, increíble {h}'],
        'en': ['What a goal from {j}! {h}', '{c} were brilliant tonight {h}',
               'Just ordered the {j} shirt, what a player {h}'],
        'it': ['Che gol di {j}! {h}', 'Il {c} gioca benissimo {h}'],
        'de': ['Was für ein Tor von {j}! {h}', '{c} heute richtig stark {h}'],
    },
    'neutro': {
        'pt': ['Jogo do {c} hoje às 20h {h}', '{j} no onze inicial do {c} {h}', 'Alguém sabe o resultado do {c}? {h}'],
        'es': ['Partido del {c} esta noche {h}', '{j} titular hoy {h}'],
        'en': ['{c} lineup is out, {j} starts {h}', 'Watching {c} tonight {h}'],
        'it': ['Formazione del {c}: gioca {j} {h}'],
        'de': ['{c} spielt heute Abend {h}'],
    },
    'negativo': {
        'pt': ['Que vergonha do {c} hoje {h}', '{j} desaparecido em campo, inaceitável {h}',
               'Polémica no {c}, assim não dá {h}', 'Não compro mais nada do {c} {h}'],
        'es': ['Qué desastre el {c} {h}', '{j} fatal hoy {h}'],
        'en': ['Awful performance from {c} {h}', '{j} was a disgrace today {h}'],
        'it': ['Che disastro il {c} {h}'],
        'de': ['Peinlicher Auftritt von {c} {h}'],
    },
}

OPINIOES = {
    5: {'pt': ['Excelente qualidade, recomendo.', 'Camisola perfeita, chegou rápido.'],
        'es': ['Calidad excelente, la recomiendo.'], 'en': ['Great quality, fits perfectly.']},
    4: {'pt': ['Boa qualidade, mas o tamanho é um pouco pequeno.', 'Gostei, estampagem bem feita.'],
        'es': ['Buena camiseta, talla un poco pequeña.'], 'en': ['Good shirt, slightly small.']},
    3: {'pt': ['Razoável para o preço.', 'Cumpre, nada de especial.'],
        'es': ['Normal, nada especial.'], 'en': ['It is fine, nothing special.']},
    2: {'pt': ['A estampagem começou a sair na primeira lavagem.', 'Demorou muito a chegar.'],
        'es': ['Llegó tarde y con defectos.'], 'en': ['Print started peeling after one wash.']},
    1: {'pt': ['Péssima qualidade, quero devolver.', 'Veio o tamanho errado.'],
        'es': ['Muy mala calidad.'], 'en': ['Terrible quality, returning it.']},
}

LINGUA_CLUBE = {1: ['es', 'es', 'en', 'pt', 'it', 'de'], 2: ['pt', 'pt', 'pt', 'en'],
                3: ['pt', 'pt', 'pt', 'en', 'es'], 4: ['en', 'en', 'en', 'pt', 'es', 'it', 'de'],
                5: ['pt', 'pt', 'pt', 'en', 'es']}


def mencao(rng: random.Random, sentimento, lingua, clube_txt, jogador_txt, hashtags):
    modelos = MENCOES[sentimento].get(lingua) or MENCOES[sentimento]['en']
    m = rng.choice(modelos)
    if '{j}' in m and not jogador_txt:
        m = m.replace('{j}', clube_txt)
    return m.format(c=clube_txt, j=jogador_txt or clube_txt, h=' '.join('#' + h for h in hashtags)).strip()


def opiniao(rng: random.Random, classificacao, lingua):
    opcoes = OPINIOES[classificacao].get(lingua) or OPINIOES[classificacao]['pt']
    return rng.choice(opcoes)
