"""
Ferramentas que a IA pode usar (o Gemini hoje, o Claude no futuro).

A IA NÃO faz conta. Ela preenche um "formulário" (os modelos abaixo) e o nosso
código calcula. Os valores em R$ (hora das máquinas, preço do kg, impostos e
margem) vêm do cadastro da oficina (oficinas/*.toml), nunca da IA.

Cada ferramenta tem:
- nome e descrição: a IA lê para saber quando usar;
- formulário (modelo Pydantic): vira o "esquema" que a IA preenche;
- função: faz o trabalho e devolve um resultado para a IA e, se for o caso,
  a memória de cálculo que vai direto para a tela (sem a IA redigitar números).

Trava contra invenção: se a IA trocar um valor do cadastro (hora, preço do kg,
margem...), esse número precisa estar no que a pessoa escreveu; senão, a conta é recusada.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError

from calculos import Material, Operacao, PedidoOrcamento, Terceiro, calcular_orcamento, resumo_em_texto
from calculos.cadastro import MaterialCadastro, Oficina
from calculos.materiais import DENSIDADES_G_CM3
from calculos.orcamento import _brl
from calculos.peso import peso_barra_redonda, peso_bloco, peso_tubo_redondo
from calculos import barras, tolerancias
import propostas


@dataclass
class ResultadoFerramenta:
    para_ia: dict[str, Any]          # o que a IA recebe de volta
    para_tela: str | None = None     # memória de cálculo mostrada à pessoa, exatamente como saiu do código
    orcamento: dict[str, Any] | None = None  # peça, quantidade e preços, para a proposta da equipe
    conferencia: dict[str, list[str]] | None = None  # o que já tem e o que falta no pedido (equipe)


# --- Formulários que a IA preenche -------------------------------------------

class Bruto(BaseModel):
    """O pedaço de material de onde sai a peça, já com o sobremetal."""

    material: str = Field(description=(
        "Chave do material no cadastro da empresa (ex.: aco_1045). Se o material não estiver no "
        "cadastro, NÃO troque por um parecido: escreva o nome como a pessoa disse (ex.: Aço 52100) "
        "e preencha densidade_parecida."))
    densidade_parecida: str | None = Field(default=None, description=(
        "Só para material FORA do cadastro: a família de densidade mais parecida. Opções: "
        + ", ".join(DENSIDADES_G_CM3) + "."))
    forma: Literal["barra_redonda", "chapa_ou_bloco", "tubo_redondo", "peso_informado"] = Field(
        description=(
            "barra_redonda: preencha diametro_mm e comprimento_mm. "
            "chapa_ou_bloco: largura_mm, espessura_mm e comprimento_mm. "
            "tubo_redondo: diametro_externo_mm, parede_mm e comprimento_mm. "
            "peso_informado: peso_kg_por_peca, quando a pessoa disse o peso."
        )
    )
    diametro_mm: float | None = Field(default=None, description=(
        "Diâmetro da BARRA comprada (o bruto), não da peça pronta. "
        "Ex.: eixo Ø50 x 500 cortado de barra Ø2\" (50,8 mm) x 505 -> 50.8."))
    comprimento_mm: float | None = Field(default=None, description=(
        "Comprimento do bruto (o pedaço cortado, com sobremetal). Se a pessoa escreveu "
        "\"bruto Ø30 x 100\", use 100 e não pergunte de novo."))
    largura_mm: float | None = None
    espessura_mm: float | None = None
    diametro_externo_mm: float | None = None
    parede_mm: float | None = None
    peso_kg_por_peca: float | None = None


class EntradaPeso(Bruto):
    quantidade: int = Field(default=1, gt=0, description="Quantidade de peças (para o peso total).")


class MaterialPedido(Bruto):
    preco_kg: float | None = Field(
        default=None, description="Só se a pessoa informou um preço do kg diferente do cadastro.")
    perda_percentual: float | None = Field(
        default=None, description="Só se a pessoa informou uma perda diferente do cadastro.")


class OperacaoPedido(BaseModel):
    maquina: str = Field(description=(
        "Chave da máquina no cadastro (ex.: torno_cnc). Se a máquina não estiver no cadastro, "
        "escreva o nome como a pessoa disse (ex.: Retífica cilíndrica) e preencha valor_hora "
        "com o valor dito pela pessoa."))
    descricao: str | None = Field(
        default=None, description="O que é feito, sem repetir o nome da máquina (ex.: desbaste e acabamento).")
    setup_horas: float = Field(ge=0, description="Horas de preparação da máquina, ditas pela pessoa. Uma vez por lote.")
    horas_por_peca: float = Field(ge=0, description="Horas por peça, ditas pela pessoa. Nunca estime.")
    valor_hora: float | None = Field(
        default=None, description="Só se a pessoa informou um valor da hora diferente do cadastro.")


class TerceiroPedido(BaseModel):
    descricao: str = Field(description="Serviço de fora ou custo extra: tratamento térmico, pintura, frete CIF, embalagem...")
    valor_por_peca: float = Field(default=0, ge=0, description="R$ por peça, dito pela pessoa.")
    valor_lote: float = Field(default=0, ge=0, description="R$ fixo para o lote todo, dito pela pessoa.")


class EntradaOrcamento(BaseModel):
    descricao_peca: str = Field(description=(
        "Resumo da peça, sem a quantidade (ex.: Eixo 1045 Ø50 x 500, pontas Ø40 h7)."))
    quantidade: int = Field(gt=0)
    materiais: list[MaterialPedido] = Field(default_factory=list, description=(
        "Material bruto da peça. Sempre inclua quando a pessoa disse o material e as medidas do "
        "bruto (ou o peso), mesmo que só haja uma operação. Só fica vazio se o material é do cliente."))
    operacoes: list[OperacaoPedido] = Field(default_factory=list)
    terceiros: list[TerceiroPedido] = Field(default_factory=list)
    impostos_percentual: float | None = Field(
        default=None, description="Só se a pessoa informou impostos diferentes do cadastro.")
    margem_percentual: float | None = Field(
        default=None, description="Só se a pessoa informou uma margem diferente do cadastro.")


class OperacaoConferencia(BaseModel):
    maquina: str = Field(description="Chave da máquina no cadastro (ex.: torno_cnc) ou o nome dito pela pessoa.")
    setup_horas: float | None = Field(default=None, ge=0, description="Só se a pessoa disse. Nunca estime.")
    horas_por_peca: float | None = Field(default=None, ge=0, description="Só se a pessoa disse. Nunca estime.")
    valor_hora: float | None = Field(default=None, description="Só se a pessoa disse o valor da hora.")


class EntradaConferencia(Bruto):
    """O que a pessoa já disse sobre o pedido. Deixe vazio o que ela não disse."""

    material: str | None = Field(default=None, description=(
        "Chave do material no cadastro (ex.: aco_1045) ou o nome dito pela pessoa. Vazio se ela não disse."))
    forma: Literal["barra_redonda", "chapa_ou_bloco", "tubo_redondo", "peso_informado"] | None = Field(
        default=None, description=(
            "Só se a pessoa disse as medidas do BRUTO (a barra ou chapa comprada, com sobremetal) ou o "
            "peso. Medida da peça pronta (ex.: \"Ø40 x 250 pronto\") NÃO é bruto: deixe forma e medidas vazias."))
    descricao_peca: str | None = Field(default=None, description=(
        "Qual é a peça, com as medidas que a pessoa deu (ex.: Flange inox 304, Eixo Ø40 x 250). "
        "Preencha sempre que a pessoa disse o nome da peça."))
    quantidade: int | None = Field(default=None, gt=0)
    material_do_cliente: bool = Field(default=False, description="true se o cliente fornece o material.")
    preco_kg: float | None = Field(default=None, description="Só se a pessoa disse o preço do kg.")
    operacoes: list[OperacaoConferencia] = Field(default_factory=list, description=(
        "Toda máquina ou operação que a pessoa citou (ex.: corte a plasma, furadeira), mesmo sem os tempos."))


class EntradaBarra(BaseModel):
    material: str = Field(description="Chave do material no cadastro (ex.: aco_1045).")
    diametro_pronto_mm: float = Field(gt=0, description="Maior diâmetro da peça PRONTA, dito pela pessoa.")
    comprimento_pronto_mm: float | None = Field(default=None, gt=0, description=(
        "Comprimento da peça PRONTA, se a pessoa disse."))
    trefilada: bool | None = Field(default=None, description=(
        "true se a pessoa disse barra trefilada; false se disse laminada. Se ela não disse, deixe vazio."))


class EntradaTolerancia(BaseModel):
    classe: str = Field(description=(
        'Código ISO exatamente como a pessoa escreveu, com a mesma letra maiúscula (furo) ou minúscula '
        '(eixo): "H7", "h7", "g6", ou um ajuste furo/eixo como "H7/g6".'))
    diametro_mm: float = Field(gt=0, description="Medida nominal em mm (ex.: 50 para Ø50 h7).")


# --- Funções auxiliares ------------------------------------------------------

def _n(valor: float) -> str:
    """50.8 -> '50,8'; 505.0 -> '505'."""
    return f"{valor:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def _material(oficina: Oficina, bruto: Bruto) -> MaterialCadastro:
    if bruto.material in oficina.materiais:
        return oficina.materiais[bruto.material]
    if bruto.densidade_parecida is None:
        raise ValueError(
            f"O material {bruto.material!r} não está no cadastro. Opções: {', '.join(oficina.materiais)}. "
            "Se for outro material, não troque por um parecido: escreva o nome que a pessoa disse "
            "e preencha densidade_parecida (e, no orçamento, preco_kg dito pela pessoa).")
    # Fora do cadastro: o preço é zero aqui e precisa vir da pessoa (conferido no orçamento).
    nome = bruto.material.replace("_", " ").strip()
    return MaterialCadastro(nome=f"{nome[:1].upper()}{nome[1:]} (fora do cadastro)",
                            densidade=bruto.densidade_parecida, preco_kg=0)


MEDIDAS_POR_FORMA = {
    "barra_redonda": ("diametro_mm", "comprimento_mm"),
    "chapa_ou_bloco": ("largura_mm", "espessura_mm", "comprimento_mm"),
    "tubo_redondo": ("diametro_externo_mm", "parede_mm", "comprimento_mm"),
    "peso_informado": ("peso_kg_por_peca",),
}


NOMES_MEDIDAS = {
    "diametro_mm": "diâmetro", "comprimento_mm": "comprimento", "largura_mm": "largura",
    "espessura_mm": "espessura", "diametro_externo_mm": "diâmetro externo", "parede_mm": "parede",
    "peso_kg_por_peca": "peso por peça",
}


def _exigir(bruto: Bruto, *campos: str) -> None:
    faltando = [c for c in campos if getattr(bruto, c) is None]
    if faltando:
        raise ValueError(f"Para a forma {bruto.forma!r} faltou: {', '.join(faltando)}. Pergunte à pessoa.")


def _peso_por_peca(bruto: Bruto, material: MaterialCadastro) -> float:
    d = material.densidade
    _exigir(bruto, *MEDIDAS_POR_FORMA[bruto.forma])
    if bruto.forma == "barra_redonda":
        return peso_barra_redonda(d, bruto.diametro_mm, bruto.comprimento_mm)
    if bruto.forma == "chapa_ou_bloco":
        return peso_bloco(d, bruto.largura_mm, bruto.espessura_mm, bruto.comprimento_mm)
    if bruto.forma == "tubo_redondo":
        return peso_tubo_redondo(d, bruto.diametro_externo_mm, bruto.parede_mm, bruto.comprimento_mm)
    if bruto.peso_kg_por_peca <= 0:
        raise ValueError("O peso por peça precisa ser maior que zero.")
    return bruto.peso_kg_por_peca


def _numeros_no_texto(texto: str) -> set[float]:
    """Todos os números escritos no texto: "R$ 150" -> 150; "0,3 h" -> 0.3; "1.500,50" -> 1500.5."""
    numeros: set[float] = set()
    for escrito in re.findall(r"\d+(?:[.,]\d+)*", texto):
        if "," in escrito:                      # jeito brasileiro: 1.500,50
            candidatos = [escrito.replace(".", "").replace(",", ".")]
        else:
            candidatos = [escrito.replace(".", "")]  # 1.500 = mil e quinhentos
            if escrito.count(".") == 1:
                candidatos.append(escrito)       # ou 0.3 escrito com ponto
        for candidato in candidatos:
            try:
                numeros.add(float(candidato))
            except ValueError:
                pass
    return numeros


# Número escrito COMO dinheiro ou porcentagem. Uma medida ("eixo Ø50") ou uma quantidade ("20 peças")
# não vale como valor: senão a IA poderia usar o 50 do Ø50 como hora da máquina e a trava deixaria passar.
DINHEIRO = re.compile(r"R\$\s*\d[\d.,]*|\d[\d.,]*\s*(?:reais|/\s*(?:h|kg|p[çc]|pe[çc]a)\b|"
                      r"por\s+(?:hora|kg|quilo|p[çc]|pe[çc]a)\b)", re.IGNORECASE)
PORCENTAGEM = re.compile(r"\d[\d.,]*\s*(?:%|por\s*cento)", re.IGNORECASE)


def _valores_escritos(texto: str, jeito: re.Pattern) -> set[float]:
    return _numeros_no_texto(" ".join(jeito.findall(texto)))


def reais_sem_fonte(texto_da_ia: str, fontes: str) -> list[str]:
    """Valores em R$ que a IA escreveu e que não aparecem nas fontes (contas da calculadora e
    falas da pessoa). Se a lista não vier vazia, a IA inventou um valor."""
    permitidos = _valores_escritos(fontes, DINHEIRO)
    return [escrito for escrito in re.findall(r"R\$\s*(\d[\d.,]*\d|\d)", texto_da_ia)
            if not any(abs(v - n) < 0.005 for v in _numeros_no_texto(escrito) for n in permitidos)]


def _conferir_valores_ditos(entrada: EntradaOrcamento, falas_da_pessoa: str) -> None:
    """Trava contra valor inventado: todo valor que substitui o cadastro (hora da máquina, preço
    do kg, perda, impostos, margem) e todo serviço de fora (frete, tratamento...) precisa estar no
    que a pessoa escreveu, como dinheiro ("R$ 120", "120/h") ou porcentagem ("25%")."""
    reais = _valores_escritos(falas_da_pessoa, DINHEIRO)
    porcentagens = _valores_escritos(falas_da_pessoa, PORCENTAGEM)
    conferir: list[tuple[str, float | None, set[float]]] = [
        ("impostos_percentual", entrada.impostos_percentual, porcentagens),
        ("margem_percentual", entrada.margem_percentual, porcentagens),
    ]
    for m in entrada.materiais:
        conferir += [(f"preco_kg de {m.material}", m.preco_kg, reais),
                     (f"perda_percentual de {m.material}", m.perda_percentual, porcentagens)]
    for o in entrada.operacoes:
        conferir.append((f"valor_hora de {o.maquina}", o.valor_hora, reais))
    for t in entrada.terceiros:  # zero = parte não usada (só por peça ou só do lote)
        conferir += [(f"valor_por_peca de {t.descricao}", t.valor_por_peca or None, reais),
                     (f"valor_lote de {t.descricao}", t.valor_lote or None, reais)]

    inventados = [f"{campo} = {_n(valor)}" for campo, valor, ditos in conferir
                  if valor is not None and not any(abs(valor - n) < 0.005 for n in ditos)]
    if inventados:
        raise ValueError(
            f"Estes valores não aparecem como R$ ou % no que a pessoa escreveu: {'; '.join(inventados)}. "
            "Nunca invente valores. Deixe o campo vazio para usar o cadastro ou, se a máquina ou "
            "o material não estiver no cadastro, pergunte o valor à pessoa.")


def _so_disse_ferro(falas_da_pessoa: str) -> bool:
    """"Ferro" sozinho pode ser aço carbono ou ferro fundido (pesos diferentes): precisa perguntar."""
    return (bool(re.search(r"\bferro\b", falas_da_pessoa, re.IGNORECASE))
            and not re.search(r"\ba[çc]o\b|fundido|nodular|cinzento", falas_da_pessoa, re.IGNORECASE))


def _descrever_bruto(bruto: Bruto, material: MaterialCadastro) -> str:
    return f"{material.nome}, {_medidas_bruto(bruto)}"


def _medidas_bruto(bruto: Bruto) -> str:
    if bruto.forma == "barra_redonda":
        medidas = f"barra redonda Ø{_n(bruto.diametro_mm)} x {_n(bruto.comprimento_mm)} mm"
    elif bruto.forma == "chapa_ou_bloco":
        medidas = (f"chapa/bloco {_n(bruto.comprimento_mm)} x {_n(bruto.largura_mm)} mm, "
                   f"{_n(bruto.espessura_mm)} mm de espessura")
    elif bruto.forma == "tubo_redondo":
        medidas = (f"tubo Ø{_n(bruto.diametro_externo_mm)} x {_n(bruto.parede_mm)} mm de parede "
                   f"x {_n(bruto.comprimento_mm)} mm")
    else:
        medidas = f"{_n(bruto.peso_kg_por_peca)} kg por peça"
    return medidas


# --- O que cada ferramenta faz -----------------------------------------------

def _calcular_peso(entrada: EntradaPeso, oficina: Oficina) -> ResultadoFerramenta:
    material = _material(oficina, entrada)
    peso = _peso_por_peca(entrada, material)
    bruto = _descrever_bruto(entrada, material)
    total = round(peso * entrada.quantidade, 3)

    # A conta vai para a tela escrita pelo código: a IA não precisa redigitar os números.
    linhas = ["Peso do material bruto", bruto]
    if entrada.forma != "peso_informado":
        linhas.append(f"Densidade: {_n(DENSIDADES_G_CM3[material.densidade])} g/cm³")
    if entrada.quantidade == 1:
        linhas.append(f"Peso: {_n(peso)} kg")
    else:
        linhas.append(f"Peso: {_n(peso)} kg por peça × {entrada.quantidade} pç = {_n(total)} kg")

    return ResultadoFerramenta(
        para_ia={
            "bruto": bruto,
            "peso_kg_por_peca": _n(peso),
            "quantidade": entrada.quantidade,
            "peso_total_kg": _n(total),
            # Lido logo antes de a IA escrever: é aqui que o modelo leve mais obedece.
            "aviso": ("A conta do peso já aparece para a pessoa abaixo da sua resposta. "
                      "Se a pessoa for cliente: o preço é feito pela equipe da empresa; peça só dados "
                      "da peça (desenho ou foto, medidas, acabamento, prazo), nunca máquinas nem tempos, "
                      "e não diga que vai enviar ou repassar nada."),
        },
        para_tela="\n".join(linhas),
    )


def _calcular_orcamento(entrada: EntradaOrcamento, oficina: Oficina) -> ResultadoFerramenta:
    materiais = []
    for m in entrada.materiais:
        cadastro = _material(oficina, m)
        if m.material not in oficina.materiais and m.preco_kg is None:
            raise ValueError(f"O material {m.material!r} não está no cadastro: pergunte à pessoa o preço do kg.")
        peso = _peso_por_peca(m, cadastro)  # primeiro: confere se as medidas estão completas
        materiais.append(Material(
            descricao=_descrever_bruto(m, cadastro),
            peso_kg_por_peca=peso,
            preco_kg=m.preco_kg if m.preco_kg is not None else cadastro.preco_kg,
            perda_percentual=m.perda_percentual if m.perda_percentual is not None else oficina.perda_percentual,
        ))

    operacoes = []
    for o in entrada.operacoes:
        maquina = oficina.maquinas.get(o.maquina)
        if maquina is None and o.valor_hora is None:
            opcoes = ", ".join(oficina.maquinas)
            raise ValueError(
                f"A máquina {o.maquina!r} não está no cadastro. Opções: {opcoes}. "
                "Se for outra máquina, pergunte à pessoa o valor da hora.")
        # Máquina fora do cadastro: "retifica_cilindrica" vira "Retifica cilindrica".
        if maquina:
            nome = maquina.nome
        else:
            nome = o.maquina.replace("_", " ").strip()
            nome = nome[:1].upper() + nome[1:]
        if not o.descricao:
            descricao = nome
        elif nome.lower() in o.descricao.lower():  # evita "Torno CNC: Torno CNC..."
            descricao = o.descricao
        else:
            descricao = f"{nome}: {o.descricao}"
        operacoes.append(Operacao(
            descricao=descricao,
            setup_horas=o.setup_horas,
            horas_por_peca=o.horas_por_peca,
            valor_hora=o.valor_hora if o.valor_hora is not None else maquina.valor_hora,
        ))

    terceiros = [Terceiro(**t.model_dump()) for t in entrada.terceiros]
    if not (materiais or operacoes or terceiros):
        raise ValueError("Informe pelo menos um material, uma operação ou um serviço de terceiro.")

    resultado = calcular_orcamento(PedidoOrcamento(
        descricao_peca=entrada.descricao_peca,
        quantidade=entrada.quantidade,
        materiais=materiais,
        operacoes=operacoes,
        terceiros=terceiros,
        impostos_percentual=(entrada.impostos_percentual if entrada.impostos_percentual is not None
                             else oficina.impostos_percentual),
        margem_percentual=(entrada.margem_percentual if entrada.margem_percentual is not None
                           else oficina.margem_percentual),
    ))

    memoria = resumo_em_texto(resultado)
    if oficina.ficticio:
        memoria = f"{oficina.nome} · valores fictícios, não é preço real\n\n{memoria}"

    # O primeiro material é o bruto principal; é por ele que se acha trabalho parecido.
    bruto = None
    if entrada.materiais:
        m = entrada.materiais[0]
        bruto = {"material": m.material, "forma": m.forma,
                 "medidas": {c: getattr(m, c) for c in MEDIDAS_POR_FORMA[m.forma]}}
        try:
            achados = propostas.parecidos(bruto)
        except (OSError, ValueError) as erro:  # arquivo de propostas estragado: a conta sai sem a comparação
            print(f"[Dust AI] Não consegui ler registros/propostas.jsonl: {erro!r}")
            achados = []
        if achados:  # só na memória (tela da equipe): a IA não vê nem mexe no preço
            linhas = [f"• nº {p.numero:04d} ({p.data:%d/%m/%Y}): {p.item.descricao_peca}, "
                      f"{p.item.quantidade} pç a {_brl(p.item.preco_unitario)}/pç" for p in achados]
            memoria += "\n\nTRABALHOS PARECIDOS JÁ APROVADOS (só para comparar):\n" + "\n".join(linhas)

    return ResultadoFerramenta(
        para_ia={
            "preco_total": _brl(resultado.preco_total),
            "preco_por_peca": _brl(resultado.preco_unitario),
            "custo_total": _brl(resultado.custo_total),
            "memoria_de_calculo": memoria,
            "aviso": "A memória de cálculo já aparece para a pessoa logo abaixo da sua resposta. Não a repita.",
        },
        para_tela=memoria,
        orcamento={"descricao_peca": resultado.descricao_peca, "quantidade": resultado.quantidade,
                   "preco_unitario": resultado.preco_unitario, "preco_total": resultado.preco_total,
                   "bruto": bruto},
    )


def _conferir_pedido(entrada: EntradaConferencia, oficina: Oficina) -> ResultadoFerramenta:
    """Lista o que o pedido já tem e o que falta para calcular_orcamento. Quem decide é o código."""
    tenho: list[str] = []
    falta: list[str] = []

    if entrada.descricao_peca:
        tenho.append(f"Peça: {entrada.descricao_peca}")
    else:
        falta.append("o que é a peça")
    if entrada.quantidade:
        tenho.append(f"Quantidade: {entrada.quantidade} pç")
    else:
        falta.append("quantidade")

    if entrada.material_do_cliente:
        tenho.append("Material: fornecido pelo cliente")
    else:
        cadastro = oficina.materiais.get(entrada.material or "")
        if not entrada.material:
            falta.append("material")
        else:
            tenho.append(f"Material: {cadastro.nome if cadastro else entrada.material}")
            if cadastro is None and entrada.preco_kg is None:
                falta.append(f"preço do kg de {entrada.material} (não está no cadastro)")
        if entrada.forma is None:
            falta.append("medidas do bruto (barra, chapa, tubo) ou o peso por peça")
        else:
            faltando = [NOMES_MEDIDAS[c] for c in MEDIDAS_POR_FORMA[entrada.forma] if getattr(entrada, c) is None]
            if faltando:
                falta.append(f"bruto: {', '.join(faltando)}")
            else:
                tenho.append(f"Bruto: {_medidas_bruto(entrada)}")

    if not entrada.operacoes:
        falta.append("operações: máquina, setup e horas por peça")
    for o in entrada.operacoes:
        maquina = oficina.maquinas.get(o.maquina)
        nome = maquina.nome if maquina else o.maquina.replace("_", " ")
        faltando = [nome_campo for nome_campo, vazio in (
            ("setup", o.setup_horas is None),
            ("horas por peça", o.horas_por_peca is None),
            ("valor da hora (máquina fora do cadastro)", maquina is None and o.valor_hora is None),
        ) if vazio]
        if faltando:
            falta.append(f"{nome}: {', '.join(faltando)}")
        else:
            tenho.append(f"{nome}: setup {_n(o.setup_horas)} h + {_n(o.horas_por_peca)} h por peça")

    return ResultadoFerramenta(
        para_ia={
            "falta": falta,
            "ja_tem": tenho,
            "aviso": ("Esta lista já aparece na tela para a pessoa. Se falta algo, pergunte tudo o que "
                      "falta numa mensagem só e curta, sem repetir a lista. Se não falta nada, chame "
                      "calcular_orcamento agora."),
        },
        conferencia={"tenho": tenho, "falta": falta},
    )


def _caso_barra(material: str, d: float, trefilada: bool) -> tuple[list[str], dict[str, Any]] | None:
    """Uma barra (laminada ou trefilada): sobremetal, bruto e, se houver tabela, a bitola."""
    faixa = barras.sobremetal(material, trefilada)
    if faixa is None:
        return None
    # "laminada" só para aço e inox; alumínio, bronze, ferro fundido etc. vêm de outro jeito
    tipo = "trefilada" if trefilada else ("laminada" if material.startswith(("aco_", "inox_")) else "não trefilada")
    minimo, maximo = d + faixa[0], d + faixa[1]
    um_valor = faixa[0] == faixa[1]  # o Fernando deu valor único para alguns materiais, não faixa
    linhas = [f"Barra {tipo}:",
              f"  sobremetal de referência {_n(faixa[0])}" + ("" if um_valor else f" a {_n(faixa[1])}")
              + f" mm no diâmetro: bruto de Ø{_n(minimo)}" + ("" if um_valor else f" a Ø{_n(maximo)}") + " mm"]
    dados: dict[str, Any] = {"tipo": tipo, "bruto_minimo_mm": minimo, "bruto_maximo_mm": maximo}
    compra = barras.faixa_de_compra(material, trefilada)
    if compra and not (compra[0] <= minimo <= compra[1]):
        linhas.append(f"  fora da faixa comum de compra (Ø{_n(compra[0])} a Ø{_n(compra[1])} mm): consultar o fornecedor")
        dados["fora_da_faixa_de_compra"] = True
        return linhas, dados
    tabela = barras.BITOLAS.get((material, trefilada))
    if tabela is None:
        linhas.append("  bitola: confirmar com o fornecedor (não há tabela de medidas desse material)")
        return linhas, dados
    barra = barras.menor_bitola(tabela, minimo)
    if barra is None:
        linhas.append(f"  passa da maior bitola da tabela ({tabela[-1][0]}): consultar o fornecedor")
        return linhas, dados
    linhas.append(f"  menor barra comercial que serve: {barra[0]} (Ø{_n(barra[1])} mm)")
    dados["barra"] = f"{barra[0]} (Ø{_n(barra[1])} mm)"
    abaixo = barras.bitola_abaixo(tabela, barra)
    if abaixo and abaixo[1] - faixa[0] > 0:
        limite = round(abaixo[1] - faixa[0], 2)
        linhas.append(f"  na barra {abaixo[0]} (Ø{_n(abaixo[1])} mm) cabe peça até Ø{_n(limite)} mm")
        dados["peca_maxima_na_barra_menor"] = f"Ø{_n(limite)} mm na barra {abaixo[0]}"
    return linhas, dados


def _sugerir_barra(entrada: EntradaBarra, oficina: Oficina) -> ResultadoFerramenta:
    d = entrada.diametro_pronto_mm
    # Sem saber o tipo da barra, mostra os dois casos: assim a IA não completa de cabeça.
    tipos = [False, True] if entrada.trefilada is None else [entrada.trefilada]
    casos = [c for c in (_caso_barra(entrada.material, d, t) for t in tipos) if c]
    if entrada.trefilada and casos and casos[0][1].get("fora_da_faixa_de_compra"):
        laminada = _caso_barra(entrada.material, d, False)  # a alternativa vem da conta, não da IA
        if laminada:
            casos.append(laminada)
    if not casos:
        raise ValueError(f"Não há referência de sobremetal para {entrada.material!r}. "
                         "Pergunte à pessoa quanto de sobremetal ela deixa.")
    c = entrada.comprimento_pronto_mm
    linhas = [f"Peça pronta Ø{_n(d)}" + (f" x {_n(c)}" if c else "") + " mm (referência: a empresa confirma)"]
    for linhas_caso, _ in casos:
        linhas += linhas_caso
    para_ia: dict[str, Any] = {"casos": [dados for _, dados in casos]}
    if c:
        folga = barras.SOBREMETAL_COMPRIMENTO_MM
        linhas.append(f"Comprimento do bruto: {_n(c + folga[0])} a {_n(c + folga[1])} mm "
                      f"({_n(folga[0])} a {_n(folga[1])} mm a mais para facear as pontas, eixo comum)")
        para_ia["comprimento_bruto_mm"] = [c + folga[0], c + folga[1]]
    return ResultadoFerramenta(
        para_ia={**para_ia, "aviso": (
            "Este resultado já aparece na tela. Não repita todos os números e não cite barra ou bitola "
            "que não esteja aqui.")},
        para_tela="\n".join(linhas),
    )


def _mm(micrometros: float) -> str:
    """-25 -> '-0,025'; 10.5 -> '0,0105' (mm, como no desenho)."""
    texto = f"{micrometros / 1000:.4f}"
    return (texto[:-1] if texto.endswith("0") else texto).replace(".", ",")


def _desvio(micrometros: float) -> str:
    """Como no desenho: +0,025, 0, -0,009."""
    return "0" if micrometros == 0 else ("+" if micrometros > 0 else "") + _mm(micrometros)


def _faixa_iso(classe: str, d: float) -> tuple[str, float, float, list[str]]:
    superior, inferior = tolerancias.desvios(classe, d)
    tipo = "furo" if classe[0].isupper() else "eixo"
    linhas = [f"{tipo.capitalize()} Ø{_n(d)} {classe}: de {_mm(d * 1000 + inferior)} a "
              f"{_mm(d * 1000 + superior)} mm (desvios {_desvio(superior)} / {_desvio(inferior)} mm; "
              f"faixa de {_mm(superior - inferior)} mm)"]
    return tipo, superior, inferior, linhas


def _tolerancia_iso(entrada: EntradaTolerancia, oficina: Oficina) -> ResultadoFerramenta:
    d = entrada.diametro_mm
    classes = [c.strip() for c in entrada.classe.split("/")]
    if len(classes) > 2 or not all(classes):
        raise ValueError('Mande uma classe ("h7") ou um ajuste furo/eixo ("H7/g6").')
    linhas: list[str] = []
    para_ia: dict[str, Any] = {}
    faixas = {}
    for classe in classes:
        tipo, superior, inferior, texto = _faixa_iso(classe, d)
        faixas[tipo] = (superior, inferior)
        linhas += texto
        para_ia[classe] = {"tipo": tipo, "desvio_superior_mm": superior / 1000,
                           "desvio_inferior_mm": inferior / 1000}
    if len(classes) == 2:
        if set(faixas) != {"furo", "eixo"}:
            raise ValueError("No ajuste, o furo vem em maiúscula e o eixo em minúscula (ex.: H7/g6).")
        (furo_sup, furo_inf), (eixo_sup, eixo_inf) = faixas["furo"], faixas["eixo"]
        folga_max, folga_min = furo_sup - eixo_inf, furo_inf - eixo_sup
        # Para a IA, campos com o nome certo: ela trocava "interferência" por "folga" ao resumir.
        if folga_min >= 0:
            tipo = f"com folga: de {_mm(folga_min)} a {_mm(folga_max)} mm"
            para_ia["ajuste"] = {"tipo": "com folga (o eixo entra solto)",
                                 "folga_minima_mm": folga_min / 1000, "folga_maxima_mm": folga_max / 1000}
        elif folga_max <= 0:
            tipo = f"com interferência (prensado): de {_mm(-folga_max)} a {_mm(-folga_min)} mm"
            para_ia["ajuste"] = {"tipo": "com interferência (prensado; NÃO tem folga)",
                                 "interferencia_minima_mm": -folga_max / 1000,
                                 "interferencia_maxima_mm": -folga_min / 1000}
        else:
            tipo = (f"de transição: pode sair com folga de até {_mm(folga_max)} mm ou "
                    f"interferência de até {_mm(-folga_min)} mm")
            para_ia["ajuste"] = {"tipo": "de transição (pode sair com folga ou com interferência)",
                                 "folga_maxima_mm": folga_max / 1000, "interferencia_maxima_mm": -folga_min / 1000}
        linhas.append(f"Ajuste {tipo}")
    linhas.append("Fonte: norma ISO 286-1")
    return ResultadoFerramenta(
        para_ia={**para_ia, "aviso": "Este resultado já aparece na tela. Não repita todos os números."},
        para_tela="\n".join(linhas),
    )


# --- Lista de ferramentas e quem executa -------------------------------------

@dataclass(frozen=True)
class Ferramenta:
    nome: str
    descricao: str
    entrada: type[BaseModel]
    funcao: Callable[[Any, Oficina], ResultadoFerramenta] = field(repr=False)


FERRAMENTAS = [
    Ferramenta(
        nome="calcular_peso",
        descricao=("Calcula o peso do material bruto de uma peça (por peça e total). "
                   "Pode usar com qualquer pessoa, cliente ou equipe da empresa."),
        entrada=EntradaPeso,
        funcao=_calcular_peso,
    ),
    Ferramenta(
        nome="calcular_orcamento",
        descricao=("Calcula custo e preço de venda com os valores do cadastro da empresa e devolve a "
                   "memória de cálculo. Use só com a equipe da empresa, nunca com cliente. "
                   "Chame só quando a pessoa tiver informado material e medidas do bruto (ou o peso), "
                   "a quantidade e, para cada operação, a máquina, o setup e as horas por peça."),
        entrada=EntradaOrcamento,
        funcao=_calcular_orcamento,
    ),
    Ferramenta(
        nome="conferir_pedido",
        descricao=("Confere um pedido de orçamento incompleto: mostra na tela da equipe o que já foi dito "
                   "e o que falta. Chame ANTES de perguntar dados que faltam para o orçamento, com o que "
                   "a pessoa já disse (deixe vazio o que ela não disse; nunca estime)."),
        entrada=EntradaConferencia,
        funcao=_conferir_pedido,
    ),
    Ferramenta(
        nome="sugerir_barra",
        descricao=("Diz de que barra sai uma peça torneada: o sobremetal de referência do material, o "
                   "diâmetro do bruto e, se a barra for trefilada, a menor bitola comercial que serve e até "
                   "que diâmetro a peça caberia na bitola abaixo. Use quando a pessoa der o diâmetro da peça "
                   "pronta e não souber o bruto, ou perguntar de que barra sai."),
        entrada=EntradaBarra,
        funcao=_sugerir_barra,
    ),
    Ferramenta(
        nome="tolerancia_iso",
        descricao=("Dá os valores exatos de uma tolerância ISO (H7, h7, g6, k6, js7...) ou de um ajuste "
                   "furo/eixo (H7/g6, H7/p6), pela tabela da norma ISO 286: medida mínima e máxima, "
                   "e se o ajuste fica com folga, de transição ou prensado. Use sempre que precisar do "
                   "valor em mm de uma tolerância ISO; nunca diga esses valores de cabeça."),
        entrada=EntradaTolerancia,
        funcao=_tolerancia_iso,
    ),
]


# Quais ferramentas cada tela tem. O cliente não tem a de orçamento: não há como a IA
# dar preço ou pedir tempo de máquina a um cliente, mesmo que ela queira.
FERRAMENTAS_POR_TELA = {
    "cliente": [f for f in FERRAMENTAS if f.nome in ("calcular_peso", "sugerir_barra", "tolerancia_iso")],
    "equipe": FERRAMENTAS,
}


def executar(nome: str, argumentos: dict[str, Any], oficina: Oficina,
             falas_da_pessoa: str | None = None) -> ResultadoFerramenta:
    """Roda a ferramenta pedida pela IA. Erro vira mensagem para a IA corrigir ou perguntar.

    falas_da_pessoa: tudo o que a pessoa escreveu na conversa. Quando vem, a calculadora
    recusa valores (hora, preço do kg, margem...) que a pessoa não disse."""
    ferramenta = next((f for f in FERRAMENTAS if f.nome == nome), None)
    if ferramenta is None:
        return ResultadoFerramenta(para_ia={"erro": f"Ferramenta desconhecida: {nome}"})
    try:
        entrada = ferramenta.entrada.model_validate(argumentos)
        if falas_da_pessoa is not None and _so_disse_ferro(falas_da_pessoa):
            raise ValueError("A pessoa disse só \"ferro\". Não calcule: pergunte se é aço carbono "
                             "(ex.: 1020) ou ferro fundido, porque o peso muda.")
        if falas_da_pessoa is not None and isinstance(entrada, EntradaOrcamento):
            _conferir_valores_ditos(entrada, falas_da_pessoa)
        return ferramenta.funcao(entrada, oficina)
    except ValidationError as erro:  # dado no formato errado (vem antes: também é um ValueError)
        problemas = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in erro.errors())
        return ResultadoFerramenta(para_ia={"erro": f"Dados inválidos: {problemas}"})
    except ValueError as erro:       # dado que não faz sentido (material fora do cadastro etc.)
        return ResultadoFerramenta(para_ia={"erro": str(erro)})
    except Exception as erro:        # defeito nosso: avisa no terminal e não derruba a conversa
        print(f"[Dust AI] Erro inesperado na ferramenta {nome}: {erro!r}")
        return ResultadoFerramenta(para_ia={"erro": "Erro interno na calculadora. Peça para a pessoa "
                                                     "conferir os dados ou tentar de novo."})


def esquema_simples(modelo: type[BaseModel]) -> dict[str, Any]:
    """Esquema do formulário no formato JSON Schema, sem as partes que confundem a IA:
    junta as referências internas ($ref) e troca "número ou vazio" por só "número"."""
    bruto = modelo.model_json_schema()
    definicoes = bruto.pop("$defs", {})

    def limpar(no: Any) -> Any:
        if isinstance(no, list):
            return [limpar(item) for item in no]
        if not isinstance(no, dict):
            return no
        if "$ref" in no:
            alvo = definicoes[no["$ref"].rsplit("/", 1)[-1]]
            extras = {k: v for k, v in no.items() if k != "$ref"}
            return limpar({**alvo, **extras})
        opcoes = no.get("anyOf")
        if opcoes and len(opcoes) == 2 and {"type": "null"} in opcoes:
            outro = next(o for o in opcoes if o != {"type": "null"})
            resto = {k: v for k, v in no.items() if k not in ("anyOf", "default")}
            return limpar({**outro, **resto})
        return {k: limpar(v) for k, v in no.items() if k != "title"}

    return limpar(bruto)


def descrever_cadastro(oficina: Oficina) -> str:
    """Texto que vai para a IA: o que a oficina tem, SEM os valores em R$."""
    maquinas = "; ".join(f"{m.nome} ({chave})" for chave, m in oficina.maquinas.items())
    materiais = "; ".join(f"{m.nome} ({chave})" for chave, m in oficina.materiais.items())
    linhas = [
        f"## Cadastro da empresa: {oficina.nome}",
        f"Máquinas e mão de obra (chave entre parênteses): {maquinas}.",
        f"Materiais (chave entre parênteses): {materiais}.",
        "Os valores em R$ (hora, preço do kg, impostos, margem) ficam com a calculadora: "
        "você não os vê e nunca deve citá-los de cabeça.",
    ]
    if oficina.ficticio:
        linhas.append("Este cadastro é de DEMONSTRAÇÃO, com valores fictícios. "
                      "Sempre que der um preço, diga que é um exemplo com valores fictícios.")
    return "\n".join(linhas)
