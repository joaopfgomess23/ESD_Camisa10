"""Motor de simulação da Camisa10: procura, vendas, stock, navegação, menções e opiniões.

A procura de cada clube e jogador segue o interesse do Google Trends com um atraso: as vendas
reagem 4 dias depois do Google Trends, as pesquisas e visualizações na loja online 2 dias
depois e as menções nas redes sociais 1 dia depois. É este atraso que o RF16 deve detetar.
O mesmo motor gera o histórico (gerador/historico.py) e os dados em tempo real (ao_vivo.py).
"""
import math
import random
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np

from comum.catalogo import (ARMAZEM, CIDADES_ONLINE, CLUBES, EQUIPAMENTOS, JOGADORES, LOJAS,
                            TAMANHOS, TRANSFERENCIAS, epoca_de, grafias_clube, grafias_jogador)
from gerador import textos


def hashtag_clube(nome):
    return nome.replace('GD ', '').replace('FC ', '').replace(' FC', '').replace(' ', '').replace("'", '')

UTC = timezone.utc
INICIO = datetime(2023, 7, 1, tzinfo=UTC)

ATRASO_VENDAS = 4 * 24          # horas
ATRASO_NAVEGACAO = 2 * 24
ATRASO_MENCOES = 1 * 24

BASE_DIA = {1: 18.0, 2: 4.0, 3: 12.0, 4: 14.0, 5: 11.0}       # camisolas/dia (rede) por clube
PERFIL_VENDAS_HORA = np.array([.2, .1, .05, .05, .05, .1, .2, .4, .6, .8, 1.1, 1.3, 1.4, 1.3, 1.2,
                               1.2, 1.3, 1.5, 1.8, 1.9, 1.8, 1.4, .9, .5])
PERFIL_VENDAS_HORA = PERFIL_VENDAS_HORA / PERFIL_VENDAS_HORA.sum()
FATOR_DIA = [0.85, 0.85, 0.85, 0.9, 1.1, 1.4, 1.2]
PESO_TAMANHO = [0.20, 0.35, 0.30, 0.15]
# afinidade de cada clube com cada loja física (o resto vai para a loja online)
AFINIDADE = {
    1: {1: 1, 2: .6, 3: 4, 4: 2, 5: 1, 6: .6, 7: 1, 8: 1},
    2: {1: 1, 2: 2.5, 3: .2, 4: .2, 5: .2, 6: .1, 7: .1, 8: .1},
    3: {1: 4, 2: 1, 3: .3, 4: .3, 5: .4, 6: .2, 7: .2, 8: .3},
    4: {1: .6, 2: .4, 3: .6, 4: .6, 5: 3, 6: 3.5, 7: .8, 8: .8},
    5: {1: 1, 2: 4, 3: .3, 4: .3, 5: .4, 6: .2, 7: .2, 8: .3},
}
PRECO = {'neutra': 90.0, 'pre-estampada': 105.0}
CUSTO = {'neutra': 45.0, 'pre-estampada': 52.0}
TAXA_GBP = 1.17                 # valor de 1 libra em euros
LOTE_CAMISOLAS, LOTE_MATERIAL = 50, 100


def sazonal(d):
    m, dia = d.month, d.day
    if m in (7, 8):
        return 1.6
    if m == 12 and dia <= 24:
        return 1.9
    if m == 1:
        return 0.8 if dia > 14 else 1.0
    if m in (2, 3):
        return 0.8
    if m in (4, 5):
        return 0.65
    if m == 6:
        return 0.4
    return 1.0


class Simulador:
    def __init__(self, interesse_clubes, interesse_jogadores, horas_base, seed=2026, erros=True):
        self.rng = random.Random(seed)
        self.np = np.random.default_rng(seed)
        self.t0 = horas_base[0]
        self.ic = interesse_clubes          # clube_id -> array horário
        self.ij = interesse_jogadores
        self.erros = erros
        # médias diárias (para fatores de procura suaves)
        self.dia_c = {k: self._diario(v) for k, v in self.ic.items()}
        self.dia_j = {k: self._diario(v) for k, v in self.ij.items()}
        self.media_c = {k: max(v.mean(), 0.5) for k, v in self.dia_c.items()}
        self.media_j = {k: max(v.mean(), 0.3) for k, v in self.dia_j.items()}
        self.clube_jog = {j[0]: j[4] for j in JOGADORES}
        for jid, origem, _, data in TRANSFERENCIAS:        # antes da transferência
            self.clube_jog[jid] = origem
        self.transf = {datetime.fromisoformat(d).date(): (jid, destino) for jid, _, destino, d in TRANSFERENCIAS}
        self.stock = defaultdict(int)                     # (sku, loja) -> quantidade
        self.produtos = {}                                # sku -> dict
        self.encomendas_pendentes = []                    # (chegada, sku, quantidade)
        self.prox_encomenda = 1_000_001
        self.prox_mencao = 1
        self.prox_opiniao = 1
        self.prox_evento = 1
        self.prox_ajuste = 1
        self.clientes = [str(uuid.UUID(int=self.rng.getrandbits(128))) for _ in range(3000)]
        self.opinioes_agendadas = defaultdict(list)       # data -> [opinião]
        self.episodios_negativos = defaultdict(list)      # clube_id -> [(início, fim)]

    # ---------------------------------------------------------------- utilitários
    @staticmethod
    def _diario(serie):
        n = len(serie) // 24 * 24
        d = serie[:n].reshape(-1, 24).mean(axis=1)
        return np.concatenate([d, d[-1:]])

    def _idx_h(self, t):
        return int((t - self.t0).total_seconds() // 3600)

    def fator(self, tipo, ident, t, atraso_h):
        i = max(0, (self._idx_h(t) - atraso_h) // 24)
        if tipo == 'c':
            s, m = self.dia_c[ident], self.media_c[ident]
        else:
            s, m = self.dia_j[ident], self.media_j[ident]
        v = s[min(i, len(s) - 1)]
        return min(4.0, max(0.3, (v / m) ** 0.7))

    def jogadores_do_clube(self, clube_id):
        return [j for j, c in self.clube_jog.items() if c == clube_id]

    # ---------------------------------------------------------------- catálogo
    def produtos_epoca(self, epoca, clube_id=None, jogador_id=None):
        """Artigos de uma época: camisolas neutras e pré-estampadas, e material de estampagem."""
        aa = epoca[-2:]
        novos = []
        for c in CLUBES:
            if clube_id and c[0] != clube_id:
                continue
            cod = c[1]
            jogs = [jogador_id] if jogador_id else self.jogadores_do_clube(c[0])
            for e in EQUIPAMENTOS:
                for t in TAMANHOS:
                    if not jogador_id:
                        novos.append(dict(sku=f'{cod}-{aa}-{e}-NEU-{t}', clube_id=c[0], jogador_id=None,
                                          equipamento=EQUIPAMENTOS[e], modalidade='neutra', tamanho=t,
                                          tipo='camisola', epoca=epoca, custo=CUSTO['neutra'], preco=PRECO['neutra']))
                    for j in jogs:
                        num = next(x[2] for x in JOGADORES if x[0] == j)
                        novos.append(dict(sku=f'{cod}-{aa}-{e}-PRE-{num:02d}-{t}', clube_id=c[0], jogador_id=j,
                                          equipamento=EQUIPAMENTOS[e], modalidade='pre-estampada', tamanho=t,
                                          tipo='camisola', epoca=epoca, custo=CUSTO['pre-estampada'],
                                          preco=PRECO['pre-estampada']))
            if not jogador_id:
                novos.append(dict(sku=f'{cod}-{aa}-MAT-PEL', clube_id=c[0], jogador_id=None, equipamento=None,
                                  modalidade=None, tamanho=None, tipo='material', epoca=epoca, custo=2.0, preco=None))
        if not clube_id and not any(p['sku'] == 'MAT-LETRAS' for p in self.produtos.values()):
            for s in ('MAT-LETRAS', 'MAT-NUMEROS'):
                novos.append(dict(sku=s, clube_id=None, jogador_id=None, equipamento=None, modalidade=None,
                                  tamanho=None, tipo='material', epoca=None, custo=1.0, preco=None))
        for p in novos:
            self.produtos[p['sku']] = p
        return novos

    def stock_inicial(self, novos, t):
        """Stock no lançamento: 3 semanas nas lojas e meia época no armazém."""
        mov = []
        for p in novos:
            procura = self.procura_esperada(p)
            for loja in LOJAS:
                lid = loja[0]
                if p['tipo'] == 'material':
                    q = 400 if lid == ARMAZEM else 60
                    if p['sku'] in ('MAT-LETRAS', 'MAT-NUMEROS'):
                        q *= 4
                elif lid == ARMAZEM:
                    q = int(procura['rede'] * 120 / LOTE_CAMISOLAS + 1) * LOTE_CAMISOLAS
                else:
                    q = int(round(procura['loja'].get(lid, 0) * 21))
                if q > 0 or lid == ARMAZEM:
                    self.stock[(p['sku'], lid)] = q
                    mov.append((p['sku'], lid, q, t))
        return mov

    def procura_esperada(self, p):
        """Procura diária esperada (camisolas/dia) de um artigo, na rede e por loja física."""
        if p['tipo'] != 'camisola':
            return {'rede': 0, 'loja': {}}
        c = p['clube_id']
        quota_mod = 0.55 if p['modalidade'] == 'neutra' else 0.45 / max(1, len(self.jogadores_do_clube(c)))
        quota = quota_mod * (0.7 if p['equipamento'] == 'Principal' else 0.3) * PESO_TAMANHO[TAMANHOS.index(p['tamanho'])]
        rede = BASE_DIA[c] * quota
        af = AFINIDADE[c]
        tot = sum(af.values())
        return {'rede': rede, 'loja': {l: rede * 0.6 * v / tot for l, v in af.items()}}

    # ---------------------------------------------------------------- procura de uma hora
    def hora(self, t, epoca_corrente):
        """Gera as encomendas, eventos e menções de uma hora. Devolve um dicionário de listas."""
        out = {'encomendas': [], 'linhas': [], 'mov_stock': [], 'navegacao': [], 'mencoes': []}
        d = t.date()
        h = t.hour
        aa = epoca_corrente[-2:]
        f_dia = sazonal(d) * FATOR_DIA[t.weekday()]
        for c in CLUBES:
            cid, cod = c[0], c[1]
            jogs = self.jogadores_do_clube(cid)
            fc = self.fator('c', cid, t, ATRASO_VENDAS)
            lam = BASE_DIA[cid] * f_dia * PERFIL_VENDAS_HORA[h] * fc
            unidades = self.np.poisson(lam)
            # pesos dos jogadores nas camisolas pré-estampadas
            pj = [self.fator('j', j, t, ATRASO_VENDAS) * (self.media_j[j] ** 0.5) for j in jogs]
            for _ in range(unidades):
                self._vender_unidade(t, cid, cod, aa, jogs, pj, out)
            # época anterior em liquidação
            if self.rng.random() < lam * 0.05:
                aa_ant = f'{int(aa) - 1:02d}'
                self._vender_unidade(t, cid, cod, aa_ant, jogs, pj, out, liquidacao=True)
            self._navegacao(t, cid, cod, aa, jogs, f_dia, out)
            self._mencoes(t, cid, jogs, out)
        return out

    def _escolher_local(self, cid):
        if self.rng.random() < 0.4:
            cidades = [x for x in CIDADES_ONLINE]
            pesos = [x[2] * (2.5 if (cid in (2, 3, 5) and x[1] == 'Portugal') or (cid == 1 and x[1] == 'Espanha')
                             or (cid == 4 and x[1] == 'Reino Unido') else 1) for x in cidades]
            cid_ent = self.rng.choices(cidades, pesos)[0]
            return 'online', ARMAZEM, cid_ent[0], cid_ent[1]
        af = AFINIDADE[cid]
        lid = self.rng.choices(list(af), list(af.values()))[0]
        loja = next(x for x in LOJAS if x[0] == lid)
        return 'fisica', lid, loja[3], loja[4]

    def _vender_unidade(self, t, cid, cod, aa, jogs, pj, out, liquidacao=False):
        canal, lid, cidade, pais = self._escolher_local(cid)
        e = 'P' if self.rng.random() < 0.7 else 'A'
        tam = self.rng.choices(TAMANHOS, PESO_TAMANHO)[0]
        pre = self.rng.random() < 0.45 and jogs
        jog_est, num_est, texto = None, None, None
        if pre:
            j = self.rng.choices(jogs, pj)[0]
            num = next(x[2] for x in JOGADORES if x[0] == j)
            sku = f'{cod}-{aa}-{e}-PRE-{num:02d}-{tam}'
            if sku not in self.produtos:     # jogador sem camisola nesta época (p. ex. antes da transferência)
                sku = f'{cod}-{aa}-{e}-NEU-{tam}'
                pre = False
        else:
            sku = f'{cod}-{aa}-{e}-NEU-{tam}'
        if sku not in self.produtos:
            return
        personalizada = (not pre) and self.rng.random() < 0.3
        if personalizada:
            if self.rng.random() < 0.8 and jogs:
                j = self.rng.choices(jogs, pj)[0]
                jog_est = j
                num_est = next(x[2] for x in JOGADORES if x[0] == j)
            else:
                texto = self.rng.choice(['SILVA', 'MARIA', 'JOÃO', 'PAPÁ', 'CAMPEÃO', 'RUI', 'ANA', 'TIAGO'])
                num_est = self.rng.randint(1, 99)
        if self.stock[(sku, lid)] <= 0:
            return                                        # rutura: venda perdida
        mats = []
        if personalizada:
            mats = [f'{cod}-{aa}-MAT-PEL', 'MAT-LETRAS', 'MAT-NUMEROS']
            if any(self.stock[(m, lid)] <= 0 for m in mats):
                personalizada, jog_est, num_est, texto, mats = False, None, None, None, []
        p = self.produtos[sku]
        preco = p['preco'] + (15.0 if personalizada else 0)
        desconto = 0.0
        if liquidacao:
            desconto = round(preco * 0.4, 2)
        elif t.month == 1 and 2 <= t.day <= 14:
            desconto = round(preco * 0.15, 2)
        moeda, taxa = ('GBP', TAXA_GBP) if canal == 'fisica' and pais == 'Reino Unido' else ('EUR', 1.0)
        if moeda == 'GBP':
            preco, desconto = round(preco / TAXA_GBP, 2), round(desconto / TAXA_GBP, 2)
        minuto = t + timedelta(minutes=self.rng.randint(0, 59), seconds=self.rng.randint(0, 59))
        # 15% das encomendas têm mais uma linha: junta à última encomenda da mesma hora e local
        ult = out['encomendas'][-1] if out['encomendas'] else None
        if ult and ult['loja_id'] == lid and ult['canal'] == canal and ult['cidade_entrega'] == cidade and self.rng.random() < 0.15:
            enc_id, linha = ult['encomenda_id'], ult['_linhas'] + 1
            ult['_linhas'] = linha
        else:
            enc_id, linha = self.prox_encomenda, 1
            self.prox_encomenda += 1
            cliente = self.rng.choice(self.clientes) if (canal == 'online' or self.rng.random() < 0.4) else None
            out['encomendas'].append(dict(encomenda_id=enc_id, data_hora=minuto, canal=canal, loja_id=lid,
                                          cliente_id=cliente, cidade_entrega=cidade, pais_entrega=pais,
                                          moeda=moeda, taxa_cambio=taxa, _linhas=1))
        qtd = 1
        preco_reg = preco
        sku_reg = sku
        if self.erros:
            r = self.rng.random()
            if r < 0.003:
                preco_reg = None                          # valor em falta dedutível
            elif r < 0.0035:
                qtd = -1                                  # erro sem correção possível
            elif r < 0.004:
                sku_reg = sku.replace('-NEU-', '-NEUX-')  # SKU inexistente
        out['linhas'].append(dict(encomenda_id=enc_id, linha=linha, sku=sku_reg, quantidade=qtd,
                                  preco_unitario=preco_reg, desconto=desconto, jogador_estampado_id=jog_est,
                                  numero_estampado=num_est, texto_estampagem=texto))
        if qtd > 0 and sku_reg == sku:
            self.stock[(sku, lid)] -= 1
            out['mov_stock'].append((sku, lid, self.stock[(sku, lid)], minuto))
            for m in mats:
                self.stock[(m, lid)] -= 1
                out['mov_stock'].append((m, lid, self.stock[(m, lid)], minuto))
        if canal == 'online' and self.rng.random() < 0.08:
            dias = self.rng.randint(3, 10)
            nota = self.rng.choices([5, 4, 3, 2, 1], [40, 30, 15, 9, 6])[0]
            ling = self.rng.choice(['pt', 'pt', 'es', 'en'])
            pub = minuto + timedelta(days=dias, hours=self.rng.randint(0, 12))
            self.opinioes_agendadas[pub.date()].append(dict(
                opiniao_id=f'op-{self.prox_opiniao}', timestamp=pub.strftime('%Y-%m-%dT%H:%M:%SZ'), sku=sku,
                classificacao=nota, lingua=ling, texto=textos.opiniao(self.rng, nota, ling)))
            self.prox_opiniao += 1

    def _navegacao(self, t, cid, cod, aa, jogs, f_dia, out):
        fc = self.fator('c', cid, t, ATRASO_NAVEGACAO)
        lam_v = BASE_DIA[cid] * 12 * f_dia * PERFIL_VENDAS_HORA[t.hour] * fc
        pj = [self.fator('j', j, t, ATRASO_NAVEGACAO) * (self.media_j[j] ** 0.5) for j in jogs]
        nome_c = next(c[2] for c in CLUBES if c[0] == cid)
        for _ in range(self.np.poisson(lam_v)):
            pre = jogs and self.rng.random() < 0.5
            e = self.rng.choice('PPPA')
            tam = self.rng.choices(TAMANHOS, PESO_TAMANHO)[0]
            if pre:
                j = self.rng.choices(jogs, pj)[0]
                num = next(x[2] for x in JOGADORES if x[0] == j)
                sku = f'{cod}-{aa}-{e}-PRE-{num:02d}-{tam}'
                if sku not in self.produtos:
                    sku = f'{cod}-{aa}-{e}-NEU-{tam}'
            else:
                sku = f'{cod}-{aa}-{e}-NEU-{tam}'
            self._evento(t, 'visualizacao', sku, None, out)
            if self.rng.random() < 0.06:
                self._evento(t, 'adicao_carrinho', sku, None, out)
                if self.rng.random() < 0.45:
                    self._evento(t, 'abandono_carrinho', sku, None, out)
        for _ in range(self.np.poisson(lam_v * 0.2)):
            if jogs and self.rng.random() < 0.55:
                j = self.rng.choices(jogs, pj)[0]
                nome = next(x[1] for x in JOGADORES if x[0] == j)
                termo = self.rng.choice(grafias_jogador(nome))
            else:
                termo = self.rng.choice(grafias_clube(nome_c)).lstrip('#')
            self._evento(t, 'pesquisa', None, termo, out)

    def _evento(self, t, tipo, sku, termo, out):
        ts = t + timedelta(minutes=self.rng.randint(0, 59), seconds=self.rng.randint(0, 59))
        cidade = self.rng.choices(CIDADES_ONLINE, [x[2] for x in CIDADES_ONLINE])[0]
        ev = dict(evento_id=f'e-{ts:%Y%m%d-%H%M%S}-{self.prox_evento:06d}', tipo=tipo,
                  timestamp=ts.strftime('%Y-%m-%dT%H:%M:%SZ'), sessao=f's-{self.rng.getrandbits(24):06x}',
                  sku=sku, pesquisa=termo, pais=cidade[1], cidade=cidade[0])
        self.prox_evento += 1
        if self.erros:
            r = self.rng.random()
            if r < 0.03:   # fuso horário local em vez de UTC
                ev['timestamp'] = (ts + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%S+01:00')
            elif r < 0.032 and sku:
                ev['sku'] = sku.replace('-NEU-', '-NUE-')                 # SKU inexistente
            elif r < 0.037:
                out['navegacao'].append(dict(ev))                       # duplicado
        out['navegacao'].append(ev)

    def em_episodio_negativo(self, cid, t):
        return any(a <= t < b for a, b in self.episodios_negativos[cid])

    def _mencoes(self, t, cid, jogs, out):
        nome_c = next(c[2] for c in CLUBES if c[0] == cid)
        fc = self.fator('c', cid, t, ATRASO_MENCOES)
        lam = BASE_DIA[cid] * 4 * PERFIL_VENDAS_HORA[t.hour] * fc     # cerca de 4 menções por camisola vendida
        neg = self.em_episodio_negativo(cid, t)
        pesos_sent = [0.2, 0.25, 0.55] if neg else [0.5, 0.35, 0.15]
        pj = [self.fator('j', j, t, ATRASO_MENCOES) * (self.media_j[j] ** 0.5) for j in jogs]
        for _ in range(self.np.poisson(lam)):
            sent = self.rng.choices(['positivo', 'neutro', 'negativo'], pesos_sent)[0]
            lingua = self.rng.choice(textos.LINGUA_CLUBE[cid])
            j = self.rng.choices(jogs, pj)[0] if jogs and self.rng.random() < 0.6 else None
            nome_j = next(x[1] for x in JOGADORES if x[0] == j) if j else None
            gc = self.rng.choice([g for g in grafias_clube(nome_c) if not g.startswith('#')])
            gj = self.rng.choice(grafias_jogador(nome_j)) if j else None
            tags = [hashtag_clube(nome_c)] if self.rng.random() < 0.7 else []
            if j and self.rng.random() < 0.5:
                tags.append(nome_j.replace(' ', ''))
            texto = textos.mencao(self.rng, sent, lingua, gc, gj, tags)
            ts = t + timedelta(minutes=self.rng.randint(0, 59), seconds=self.rng.randint(0, 59))
            m = dict(mencao_id=f'sm-{self.prox_mencao}', plataforma=self.rng.choice(['rede_a', 'rede_b']),
                     timestamp=ts.strftime('%Y-%m-%dT%H:%M:%SZ'), lingua=lingua, texto=texto, hashtags=tags,
                     _sentimento_gerado=sent)
            self.prox_mencao += 1
            if self.erros and self.rng.random() < 0.002:
                m['timestamp'] = None                                    # sem data: quarentena
            out['mencoes'].append(m)

    # ---------------------------------------------------------------- reposição diária e compras
    def reposicao(self, t, epoca):
        """06h00: o armazém repõe as lojas abaixo de 12 dias de cobertura e compra ao fornecedor."""
        mov = []
        chegadas = [e for e in self.encomendas_pendentes if e[0] <= t]
        self.encomendas_pendentes = [e for e in self.encomendas_pendentes if e[0] > t]
        for _, sku, q in chegadas:
            self.stock[(sku, ARMAZEM)] += q
            mov.append((sku, ARMAZEM, self.stock[(sku, ARMAZEM)], t))
        aa = epoca[-2:]
        f = sazonal(t.date())
        pendentes = {s for _, s, _ in self.encomendas_pendentes}
        for sku, p in self.produtos.items():
            corrente = (p['epoca'] == epoca) or p['epoca'] is None
            if not corrente:
                continue
            if p['tipo'] == 'material':
                for lid in range(1, 9):
                    if self.stock[(sku, lid)] < 20 and self.stock[(sku, ARMAZEM)] > 0:
                        q = min(60, self.stock[(sku, ARMAZEM)])
                        self.stock[(sku, ARMAZEM)] -= q
                        self.stock[(sku, lid)] += q
                        mov += [(sku, ARMAZEM, self.stock[(sku, ARMAZEM)], t), (sku, lid, self.stock[(sku, lid)], t)]
                if self.stock[(sku, ARMAZEM)] < 150 and sku not in pendentes:
                    self.encomendas_pendentes.append((t + timedelta(days=5), sku, 3 * LOTE_MATERIAL))
                continue
            pe = self.procura_esperada(p)
            for lid, dia in pe['loja'].items():
                alvo = dia * f * 30
                if self.stock[(sku, lid)] < dia * f * 12 and self.stock[(sku, ARMAZEM)] > 0:
                    q = min(int(round(alvo - self.stock[(sku, lid)])), self.stock[(sku, ARMAZEM)])
                    if q > 0:
                        self.stock[(sku, ARMAZEM)] -= q
                        self.stock[(sku, lid)] += q
                        mov += [(sku, ARMAZEM, self.stock[(sku, ARMAZEM)], t), (sku, lid, self.stock[(sku, lid)], t)]
            antes_abril = not (4 <= t.month <= 6)
            if antes_abril and self.stock[(sku, ARMAZEM)] < pe['rede'] * f * 14 and sku not in pendentes:
                q = max(LOTE_CAMISOLAS, int(math.ceil(pe['rede'] * f * 30 / LOTE_CAMISOLAS)) * LOTE_CAMISOLAS)
                # nem sempre o fornecedor tem o artigo disponível: cria ruturas realistas
                atraso = 5 if self.rng.random() < 0.85 else self.rng.randint(10, 20)
                self.encomendas_pendentes.append((t + timedelta(days=atraso), sku, q))
        return mov

    def ajustes(self, t):
        """Contagens físicas mensais: pequenos ajustes por furto, dano, erro de registo ou devolução."""
        out = []
        for (sku, lid), q in list(self.stock.items()):
            if q > 3 and self.rng.random() < 0.02:
                motivo = self.rng.choices(['furto', 'dano', 'erro de registo', 'devolucao'], [3, 2, 3, 2])[0]
                delta = -self.rng.randint(1, 2) if motivo in ('furto', 'dano') else self.rng.choice([-1, 1, 2])
                self.stock[(sku, lid)] += delta
                out.append(dict(ajuste_id=self.prox_ajuste, sku=sku, loja_id=lid,
                                data_hora=t + timedelta(minutes=self.rng.randint(0, 50)),
                                quantidade=delta, motivo=motivo, nova=self.stock[(sku, lid)]))
                self.prox_ajuste += 1
        return out

    def planear_episodios(self, inicio, fim, extra=()):
        """Episódios de sentimento negativo (polémicas), 2 por época e por clube, mais os indicados."""
        for c in CLUBES:
            d = inicio
            while d < fim:
                for _ in range(2):
                    a = d + timedelta(days=self.rng.randint(20, 340), hours=self.rng.randint(0, 23))
                    self.episodios_negativos[c[0]].append((a, a + timedelta(hours=self.rng.randint(36, 96))))
                d += timedelta(days=365)
        for cid, a, b in extra:
            self.episodios_negativos[cid].append((a, b))
