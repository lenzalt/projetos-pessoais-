"""
Testes do cadastro da oficina e das ferramentas que a IA usa.
Rodar: .venv\\Scripts\\python -m pytest
"""

import json
import re

from calculos.cadastro import carregar_oficina
from motor_ia.ferramentas import FERRAMENTAS, descrever_cadastro, esquema_simples, executar

OFICINA = carregar_oficina("exemplo")

# O mesmo eixo da mensagem de teste (gabarito: R$ 4.507,32)
EIXO = {
    "descricao_peca": "Eixo SAE 1045 Ø50 x 500, pontas Ø40 h7",
    "quantidade": 20,
    "materiais": [{"material": "aco_1045", "forma": "barra_redonda",
                   "diametro_mm": 50.8, "comprimento_mm": 505}],
    "operacoes": [
        {"maquina": "serra_fita", "setup_horas": 0.2, "horas_por_peca": 0.1},
        {"maquina": "torno_cnc", "descricao": "desbaste e acabamento", "setup_horas": 1.5, "horas_por_peca": 0.4},
    ],
}


def test_cadastro_exemplo_e_ficticio():
    assert OFICINA.ficticio is True
    assert OFICINA.maquinas["torno_cnc"].valor_hora == 140
    assert OFICINA.materiais["aco_1045"].preco_kg == 9.50


def test_orcamento_com_valores_do_cadastro_bate_com_o_gabarito():
    r = executar("calcular_orcamento", EIXO, OFICINA)
    assert "erro" not in r.para_ia
    assert r.para_ia["preco_total"] == "R$ 4.507,32"
    assert r.para_ia["preco_por_peca"] == "R$ 225,37"
    assert "R$ 1.602,98" in r.para_tela          # material: 8,035 kg × 1,05 × 9,50 × 20
    assert "valores fictícios" in r.para_tela    # aviso sempre presente na oficina exemplo


def test_peso_informado_da_o_mesmo_resultado():
    pedido = {**EIXO, "materiais": [{"material": "aco_1045", "forma": "peso_informado", "peso_kg_por_peca": 8.035}]}
    assert executar("calcular_orcamento", pedido, OFICINA).para_ia["preco_total"] == "R$ 4.507,32"


def test_valor_dito_pela_pessoa_substitui_o_cadastro():
    pedido = {**EIXO, "margem_percentual": 25,
              "terceiros": [{"descricao": "Frete CIF", "valor_lote": 150}]}
    r = executar("calcular_orcamento", pedido, OFICINA)
    assert "Margem (25% do preço)" in r.para_tela
    assert "Frete CIF" in r.para_tela


def test_maquina_fora_do_cadastro_sem_valor_vira_erro_claro():
    pedido = {**EIXO, "operacoes": [{"maquina": "retifica", "setup_horas": 1, "horas_por_peca": 0.2}]}
    r = executar("calcular_orcamento", pedido, OFICINA)
    assert "não está no cadastro" in r.para_ia["erro"]
    assert r.para_tela is None


def test_maquina_fora_do_cadastro_com_valor_dito_funciona():
    pedido = {**EIXO, "operacoes": [{"maquina": "Retífica cilíndrica", "setup_horas": 1,
                                     "horas_por_peca": 0.2, "valor_hora": 200}]}
    assert "erro" not in executar("calcular_orcamento", pedido, OFICINA).para_ia


AÇO_52100 = {"material": "Aço 52100", "densidade_parecida": "aco_carbono",
             "forma": "barra_redonda", "diametro_mm": 50.8, "comprimento_mm": 505}


def test_material_fora_do_cadastro_sem_preco_pede_o_preco():
    r = executar("calcular_orcamento", {**EIXO, "materiais": [AÇO_52100]}, OFICINA)
    assert "pergunte à pessoa o preço do kg" in r.para_ia["erro"]


def test_material_fora_do_cadastro_sem_densidade_nao_vira_outro():
    r = executar("calcular_peso", {"material": "Aço 52100", "forma": "barra_redonda",
                                    "diametro_mm": 50, "comprimento_mm": 300}, OFICINA)
    assert "não troque por um parecido" in r.para_ia["erro"]


def test_material_fora_do_cadastro_com_preco_dito_funciona():
    pedido = {**EIXO, "materiais": [{**AÇO_52100, "preco_kg": 22}]}
    r = executar("calcular_orcamento", pedido, OFICINA, falas_da_pessoa="aço 52100 a R$ 22 o kg")
    assert "erro" not in r.para_ia
    assert "Aço 52100 (fora do cadastro)" in r.para_tela
    # o mesmo bruto do eixo (8,035 kg) com o preço dito: 8,035 × 1,05 × 22 × 20 = R$ 3.712,17
    assert "R$ 3.712,17" in r.para_tela


RETIFICA = {**EIXO, "operacoes": [{"maquina": "Retífica cilíndrica", "setup_horas": 0.5,
                                   "horas_por_peca": 0.2, "valor_hora": 120}]}


def test_trava_recusa_valor_da_hora_que_a_pessoa_nao_disse():
    # Caso real: a IA inventou R$ 120/h para uma retífica que não está no cadastro.
    falas = "Sou orçamentista. 5 pinos de aço 1020, bruto Ø30 x 100 mm, retífica: setup 0,5 h e 0,2 h por peça."
    r = executar("calcular_orcamento", RETIFICA, OFICINA, falas)
    assert "valor_hora de Retífica cilíndrica = 120" in r.para_ia["erro"]
    assert r.para_tela is None


def test_trava_aceita_valor_dito_pela_pessoa():
    falas = "Retífica: setup 0,5 h e 0,2 h por peça.\nA hora da retífica é R$ 120,00."
    assert "erro" not in executar("calcular_orcamento", RETIFICA, OFICINA, falas).para_ia


def test_trava_confere_margem_e_preco_do_kg():
    pedido = {**EIXO, "margem_percentual": 25,
              "materiais": [{**EIXO["materiais"][0], "preco_kg": 11.4}]}
    assert "erro" not in executar("calcular_orcamento", pedido, OFICINA,
                                  "Refaz com margem de 25% e aço a R$ 11,40/kg").para_ia
    erro = executar("calcular_orcamento", pedido, OFICINA, "Refaz com margem de 25%").para_ia["erro"]
    assert "preco_kg de aco_1045 = 11,4" in erro and "margem" not in erro


def test_trava_nao_atrapalha_quando_usa_o_cadastro():
    assert "erro" not in executar("calcular_orcamento", EIXO, OFICINA, "20 eixos, sem valores").para_ia


def test_numeros_escritos_de_varios_jeitos():
    from motor_ia.ferramentas import _numeros_no_texto
    numeros = _numeros_no_texto('R$ 150, 0,3 h, 1.500,50, 2.5 e Ø2"')
    assert {150, 0.3, 1500.5, 2.5, 2} <= numeros


def test_maquina_fora_do_cadastro_aparece_com_nome_legivel():
    pedido = {**EIXO, "operacoes": [{"maquina": "retifica_cilindrica", "descricao": "acabamento",
                                     "setup_horas": 1, "horas_por_peca": 0.2, "valor_hora": 200}]}
    memoria = executar("calcular_orcamento", pedido, OFICINA).para_tela
    assert "Retifica cilindrica: acabamento" in memoria
    assert "retifica_cilindrica" not in memoria


def test_chapa_mostra_a_espessura_por_extenso():
    r = executar("calcular_peso", {"material": "inox_304", "forma": "chapa_ou_bloco", "comprimento_mm": 250,
                                   "largura_mm": 250, "espessura_mm": 12}, OFICINA)
    assert r.para_ia["bruto"] == "Inox 304, chapa/bloco 250 x 250 mm, 12 mm de espessura"


def test_medida_faltando_vira_erro_claro():
    pedido = {**EIXO, "materiais": [{"material": "aco_1045", "forma": "barra_redonda", "diametro_mm": 50.8}]}
    assert "faltou: comprimento_mm" in executar("calcular_orcamento", pedido, OFICINA).para_ia["erro"]


def test_tempo_faltando_vira_erro_claro():
    pedido = {**EIXO, "operacoes": [{"maquina": "torno_cnc", "setup_horas": 1.5}]}
    assert "horas_por_peca" in executar("calcular_orcamento", pedido, OFICINA).para_ia["erro"]


def test_calcular_peso():
    r = executar("calcular_peso", {"material": "aco_1045", "forma": "barra_redonda",
                                   "diametro_mm": 50, "comprimento_mm": 500, "quantidade": 20}, OFICINA)
    assert r.para_ia["peso_kg_por_peca"] == "7,707"
    assert r.para_ia["peso_total_kg"] == "154,14"
    # A conta vai para a tela escrita pelo código, sem preço (pode aparecer para cliente).
    assert "7,707 kg por peça × 20 pç = 154,14 kg" in r.para_tela
    assert "Densidade: 7,85 g/cm³" in r.para_tela
    assert "R$" not in r.para_tela


def test_a_ia_nunca_ve_os_valores_do_cadastro():
    texto = descrever_cadastro(OFICINA)
    assert "torno_cnc" in texto and "aco_1045" in texto
    assert not re.search(r"R\$\s*\d", texto)          # nenhum valor em reais
    assert "140.0" not in texto and "9.5" not in texto and "/h" not in texto and "/kg" not in texto


def test_esquemas_sem_referencias_internas():
    for ferramenta in FERRAMENTAS:
        texto = json.dumps(esquema_simples(ferramenta.entrada))
        assert "$ref" not in texto and "anyOf" not in texto


def test_trava_pega_preco_inventado_pela_ia():
    from motor_ia.ferramentas import reais_sem_fonte
    # Caso real: a IA escreveu R$ 380,48 sem usar a calculadora (o certo era R$ 345,25).
    memoria = "PREÇO TOTAL: R$ 345,25 (R$ 69,05 por peça)"
    falas = "Zincagem a R$ 1,50 por peça, frete de R$ 1.200,00"
    assert reais_sem_fonte("O valor total é de R$ 380,48.", memoria + falas) == ["380,48"]
    assert reais_sem_fonte("Total R$ 345,25 (R$ 69,05 por peça), zincagem R$ 1,50, frete R$ 1.200,00.",
                           memoria + falas) == []
    assert reais_sem_fonte("Sem valores aqui.", "") == []


def test_so_ferro_pede_para_confirmar_o_material():
    peso = {"material": "aco_1020", "forma": "barra_redonda", "diametro_mm": 60, "comprimento_mm": 200}
    r = executar("calcular_peso", peso, OFICINA, falas_da_pessoa="peso de um tarugo de ferro Ø60 x 200")
    assert "ferro fundido" in r.para_ia["erro"]
    respondeu = "peso de um tarugo de ferro Ø60 x 200\naço 1020"
    assert "erro" not in executar("calcular_peso", peso, OFICINA, falas_da_pessoa=respondeu).para_ia


def test_conferir_pedido_lista_o_que_falta():
    r = executar("conferir_pedido", {
        "descricao_peca": "Eixo 1045", "material": "aco_1045", "forma": "barra_redonda", "diametro_mm": 50.8,
        "operacoes": [{"maquina": "torno_cnc", "setup_horas": 1.5}, {"maquina": "retifica_cilindrica"}],
    }, OFICINA)
    assert r.conferencia["falta"] == [
        "quantidade",
        "bruto: comprimento",
        "Torno CNC: horas por peça",
        "retifica cilindrica: setup, horas por peça, valor da hora (máquina fora do cadastro)",
    ]
    assert "Material: Aço SAE 1045" in r.conferencia["tenho"]


def test_conferir_pedido_completo_nao_falta_nada():
    r = executar("conferir_pedido", {**EIXO, "material": "aco_1045", "forma": "barra_redonda",
                                     "diametro_mm": 50.8, "comprimento_mm": 505}, OFICINA)
    assert r.conferencia["falta"] == []
    assert "Bruto: barra redonda Ø50,8 x 505 mm" in r.conferencia["tenho"]


def test_materiais_novos_tem_sobremetal():
    # Valores do Fernando (10/12/2026): A36 laminado 2 mm, sem trefilado; 5052 laminado 1,5 e trefilado 0,5.
    tela = executar("sugerir_barra", {"material": "aco_a36", "diametro_pronto_mm": 40}, OFICINA).para_tela
    assert "Barra laminada" in tela and "bruto de Ø42 mm" in tela and "trefilada" not in tela
    tela = executar("sugerir_barra", {"material": "aluminio_5052", "diametro_pronto_mm": 40}, OFICINA).para_tela
    assert "bruto de Ø41,5 mm" in tela and "bruto de Ø40,5 mm" in tela
    tela = executar("sugerir_barra", {"material": "inox_303", "diametro_pronto_mm": 45, "trefilada": False},
                    OFICINA).para_tela   # Fernando, 11/12/2026: 303 laminado 3 mm no diâmetro
    assert "bruto de Ø48 mm" in tela and 'menor barra comercial que serve: 1.15/16" (Ø49,21 mm)' in tela


def test_conferir_material_fora_do_cadastro_pede_preco():
    r = executar("conferir_pedido", {"material": "Aço 52100", "material_do_cliente": False}, OFICINA)
    assert "preço do kg de Aço 52100 (não está no cadastro)" in r.conferencia["falta"]


def test_barra_1045_trefilada_para_eixo_50():
    r = executar("sugerir_barra", {"material": "aco_1045", "diametro_pronto_mm": 50, "trefilada": True}, OFICINA)
    assert "sobremetal de referência 1 mm no diâmetro: bruto de Ø51 mm" in r.para_tela  # 1045 trefilado: 1 mm
    assert 'menor barra comercial que serve: 2.1/16" (Ø52,39 mm)' in r.para_tela
    assert 'na barra 2" (Ø50,8 mm) cabe peça até Ø49,8 mm' in r.para_tela


def test_trefilado_sem_tabela_de_bitolas_so_da_o_bruto():
    r = executar("sugerir_barra", {"material": "aluminio_6061", "diametro_pronto_mm": 30, "trefilada": True}, OFICINA)
    assert "0,5 a 1 mm" in r.para_tela and "Ø30,5 a Ø31 mm" in r.para_tela
    assert "menor barra comercial" not in r.para_tela            # não há lista de alumínio trefilado


def test_inox_e_aluminio_tem_bitolas():
    # Elinox (inox polido) e Termoníquel (alumínio 6351 extrudado), lidas em 10/12/2026.
    inox = executar("sugerir_barra", {"material": "inox_304", "diametro_pronto_mm": 30, "trefilada": True},
                    OFICINA).para_tela
    assert 'menor barra comercial que serve: 1.1/4" (Ø31,75 mm)' in inox
    assert 'na barra 1.3/16" (Ø30,16 mm) cabe peça até Ø29,66 mm' in inox
    al = executar("sugerir_barra", {"material": "aluminio_6351", "diametro_pronto_mm": 40, "trefilada": False},
                  OFICINA).para_tela
    assert 'menor barra comercial que serve: 2" (Ø50,8 mm)' in al   # a lista pula de 1.1/2" para 2"
    grande = executar("sugerir_barra", {"material": "inox_420", "diametro_pronto_mm": 600, "trefilada": True},
                      OFICINA).para_tela
    assert 'passa da maior bitola da tabela (20")' in grande
    laminada = executar("sugerir_barra", {"material": "inox_304", "diametro_pronto_mm": 40, "trefilada": False},
                        OFICINA).para_tela
    assert 'menor barra comercial que serve: 1.11/16" (Ø42,86 mm)' in laminada   # 40 + 2 a 3 mm


def test_barra_laminada_so_da_o_bruto():
    r = executar("sugerir_barra", {"material": "aco_4340", "diametro_pronto_mm": 80, "trefilada": False}, OFICINA)
    assert "2 a 4 mm" in r.para_tela and "Ø82 a Ø84 mm" in r.para_tela
    assert "menor barra comercial" not in r.para_tela            # não há tabela de laminada
    bronze = executar("sugerir_barra", {"material": "bronze_tm23", "diametro_pronto_mm": 80}, OFICINA)
    assert "laminada" not in bronze.para_tela                    # bronze não é "laminada"


def test_barra_sem_referencia_pergunta():
    r = executar("sugerir_barra", {"material": "aco_52100", "diametro_pronto_mm": 50}, OFICINA)
    assert "Não há referência de sobremetal" in r.para_ia["erro"]
    ptfe = executar("sugerir_barra", {"material": "ptfe", "diametro_pronto_mm": 50}, OFICINA).para_tela
    assert "bruto de Ø53 mm" in ptfe and "bruto de Ø52 mm" in ptfe  # Fernando, 10/12/2026: PTFE 3 e 2 mm


def test_sem_dizer_o_tipo_mostra_laminada_e_trefilada():
    r = executar("sugerir_barra", {"material": "aco_1045", "diametro_pronto_mm": 50}, OFICINA)
    assert "Barra laminada:" in r.para_tela and "bruto de Ø52 mm" in r.para_tela
    assert "Barra trefilada:" in r.para_tela and 'menor barra comercial que serve: 2.1/16"' in r.para_tela
    assert len(r.para_ia["casos"]) == 2


def test_bruto_fora_da_faixa_de_compra_avisa():
    r = executar("sugerir_barra", {"material": "aco_1045", "diametro_pronto_mm": 100, "trefilada": True}, OFICINA)
    assert "fora da faixa comum de compra (Ø6 a Ø80 mm)" in r.para_tela   # 1045 trefilado vai até 80
    assert "menor barra comercial" not in r.para_tela
    assert "Barra laminada:" in r.para_tela and "bruto de Ø102 mm" in r.para_tela  # alternativa
    dentro = executar("sugerir_barra", {"material": "aco_1045", "diametro_pronto_mm": 50, "trefilada": True}, OFICINA)
    assert "fora da faixa" not in dentro.para_tela


def test_com_comprimento_mostra_o_bruto_no_comprimento():
    r = executar("sugerir_barra", {"material": "aco_1045", "diametro_pronto_mm": 40,
                                   "comprimento_pronto_mm": 300, "trefilada": True}, OFICINA)
    assert "Peça pronta Ø40 x 300 mm" in r.para_tela
    assert "Comprimento do bruto: 303 a 305 mm" in r.para_tela
    sem = executar("sugerir_barra", {"material": "aco_1045", "diametro_pronto_mm": 40}, OFICINA)
    assert "Comprimento do bruto" not in sem.para_tela


def test_trava_recusa_frete_que_a_pessoa_nao_disse():
    # Caso da auditoria (10/12/2026): a pessoa disse só "com frete CIF" e a IA pôs R$ 380.
    pedido = {**EIXO, "terceiros": [{"descricao": "Frete CIF", "valor_lote": 380}]}
    erro = executar("calcular_orcamento", pedido, OFICINA, "20 eixos Ø50 x 500, com frete CIF").para_ia["erro"]
    assert "valor_lote de Frete CIF = 380" in erro
    assert "erro" not in executar("calcular_orcamento", pedido, OFICINA,
                                  "20 eixos, frete CIF de R$ 380,00").para_ia


def test_medida_da_peca_nao_vale_como_valor():
    # Caso da auditoria: o 50 do "Ø50" virou a hora do torno (R$ 50 em vez dos R$ 140 do cadastro).
    pedido = {**EIXO, "operacoes": [{"maquina": "torno_cnc", "setup_horas": 1.5,
                                     "horas_por_peca": 0.4, "valor_hora": 50}], "margem_percentual": 20}
    erro = executar("calcular_orcamento", pedido, OFICINA, "20 eixos Ø50 x 500, torno 1,5 h e 0,4 h").para_ia["erro"]
    assert "valor_hora de torno_cnc = 50" in erro and "margem_percentual = 20" in erro
    assert "erro" not in executar("calcular_orcamento", pedido, OFICINA,
                                  "20 eixos Ø50, torno a 50/h, margem de 20%").para_ia


def test_resposta_com_medida_escrita_como_reais_e_pega():
    from motor_ia.ferramentas import reais_sem_fonte
    assert reais_sem_fonte("A hora fica em R$ 50.", "eixo Ø50 x 300") == ["50"]
    assert reais_sem_fonte("A hora fica em R$ 50.", "torno a R$ 50 a hora") == []


def test_aluminio_6351_e_inox_420_tem_sobremetal():
    # Valores do Fernando (10/12/2026): 6351 laminado 1 a 3 mm, trefilado 0,2 a 0,5 mm; 420 laminado 2 a 4 mm.
    tela = executar("sugerir_barra", {"material": "aluminio_6351", "diametro_pronto_mm": 40}, OFICINA).para_tela
    assert "bruto de Ø41 a Ø43 mm" in tela and "bruto de Ø40,2 a Ø40,5 mm" in tela
    tela = executar("sugerir_barra", {"material": "inox_420", "diametro_pronto_mm": 40, "trefilada": False},
                    OFICINA).para_tela
    assert "Barra laminada" in tela and "bruto de Ø42 a Ø44 mm" in tela
