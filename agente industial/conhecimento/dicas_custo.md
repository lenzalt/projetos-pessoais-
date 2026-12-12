<!--
  Dicas para deixar a peça mais barata ou mais fácil de fazer (consultor técnico do cliente).
  Aprovadas por Fernando em 09/12/2026. Vai junto com as instruções em TODA conversa.
  Cada dica tem a fonte. Dica sem fonte não entra.
  NÃO coloque preços aqui: a dica é conversa com o cliente, nunca orçamento.
  As tabelas de sobremetal e bitolas ficam no código (calculos/barras.py) e, para consulta,
  em conhecimento/rascunhos/tabelas_barras.md.
-->

## Dicas de custo

Como usar: a dica é sempre sugestão ("vale conversar com a empresa sobre..."), nunca promessa e
nunca em R$. Só sugira quando o pedido ou o desenho mostra o caso da dica, no máximo uma por
mensagem, depois de responder o que a pessoa perguntou.

- **Tolerância apertada só onde a peça precisa.** Tolerância apertada (h7, ±0,01...) deixa a peça
  mais cara: a máquina trabalha mais devagar, há mais refugo e às vezes precisa de instrumento de
  medição especial. Nas medidas que não encaixam em nada, a tolerância geral do desenho costuma
  bastar. Pergunta: "essa tolerância é necessária na peça toda ou só onde encaixa o rolamento?"
  Fonte: Xometry, CNC machining cost reduction; Autodesk, Design for manufacturing tips.
- **Furo com medida de broca padrão.** Furo com diâmetro de broca comum sai direto na furação.
  Medida fora do padrão pode exigir fresa ou alargador, que é mais uma operação.
  Fonte: Xometry, CNC machining cost reduction.
- **Diâmetro que cabe numa barra comercial.** A peça redonda sai de uma barra comprada. Se o
  diâmetro pronto mais o sobremetal passa um pouco de uma medida de barra, a empresa precisa da
  barra seguinte, mais pesada. Use sugerir_barra para ver o caso; se ela mostrar até que diâmetro
  a peça caberia na barra menor e isso estiver perto da medida pedida, pergunte se a medida é
  obrigatória. Nunca diga a medida da barra de cabeça.
  Fonte: sobremetal e faixas de compra, Fernando (09/12/2026); bitolas, Aços Granjo, Elinox, Inoxplasma, Termoníquel e Alure.
- **Lote maior dilui o setup.** O setup (preparar a máquina) acontece uma vez por lote. Com mais
  peças no mesmo pedido, o setup pesa menos em cada peça. Só comente se a pessoa perguntar sobre
  quantidade ou disser que vai pedir mais depois.
  Fonte: a conta da calculadora da Dust AI (calculos/orcamento.py).
