/*
  Dust AI: comportamento da tela de chat.

  Como funciona:
  - A conversa fica guardada na lista `historico`, aqui no navegador.
  - A cada mensagem, mandamos o histórico INTEIRO para o servidor (/api/chat),
    porque a IA não guarda memória sozinha.
  - A resposta volta e é mostrada na tela. Se houve conta, a memória de cálculo
    (escrita pela calculadora, não pela IA) aparece num bloco separado.
  - Cada conversa fica salva neste navegador e aparece na lista da esquerda (ver "Conversas salvas").
*/

const conversa = document.getElementById("conversa");
const sugestoes = document.getElementById("sugestoes");
const formulario = document.getElementById("formulario");
const campo = document.getElementById("campo-mensagem");
const botaoEnviar = document.getElementById("botao-enviar");
const botaoNova = document.getElementById("nova-conversa");
const seloMotor = document.getElementById("selo-motor");
const botaoAnexar = document.getElementById("botao-anexar");
const campoArquivo = document.getElementById("campo-arquivo");
const areaPendentes = document.getElementById("anexos-pendentes");
const listaPendentes = document.getElementById("anexos-lista");

const MAXIMO_ANEXOS = 3;                 // por conversa (o servidor confere de novo)
const TAMANHO_MAXIMO_PDF = 5 * 1024 * 1024;
const LADO_MAXIMO_FOTO = 2000;           // px: leve para mandar no 4G, legível para ler cotas
let pendentes = [];                      // arquivos escolhidos e ainda não enviados: { nome, tipo, dados }

// Tela da equipe (/equipe) ou do cliente (qualquer outro endereço)
const tela = location.pathname.startsWith("/equipe") ? "equipe" : "cliente";
if (tela === "equipe") {
  document.body.classList.add("tela-equipe");
  document.querySelector(".marca-sub").textContent = "Equipe";
  document.title = "Dust AI · Equipe";
  const linkEmpresa = document.createElement("a");
  linkEmpresa.href = "/empresa";
  linkEmpresa.className = "botao-fantasma";
  linkEmpresa.textContent = "Empresa";
  linkEmpresa.title = "Valores da empresa: hora das máquinas, preço do kg, margem";
  document.querySelector(".topo-acoes").append(linkEmpresa);
  document.querySelector(".marca").href = "/equipe";

  // Cadastro ainda com valores de exemplo: os preços sairiam errados. Avisa antes da primeira mensagem.
  fetch("/api/oficina").then((r) => r.ok ? r.json() : null).then((dados) => {
    if (!dados || !dados.oficina.ficticio) return;
    const aviso = document.createElement("p");
    aviso.className = "aviso-cadastro";
    aviso.innerHTML = 'Os preços ainda são de exemplo. Antes de orçar, cadastre a hora das máquinas, o preço do material e a margem da sua empresa. <a href="/empresa">Cadastrar minha empresa</a>';
    document.getElementById("titulo-inicio").after(aviso);
  }).catch(() => {});  // sem resposta do servidor: o chat funciona igual, só sem o aviso
}

// Tela vazia (poeira, caixa no meio) ou conversa (caixa embaixo): o CSS e a poeira leem isto
const DICA_INICIO = campo.placeholder;
function mudarEstado(estado) {
  document.documentElement.dataset.estado = estado;
  // na conversa a caixa fica baixa, com uma dica curta que cabe numa linha do celular
  campo.placeholder = estado === "inicio" ? DICA_INICIO : "Escreva sua mensagem…";
  campo.rows = estado === "inicio" ? 2 : 1;
  ajustarAltura();
}

// Sugestões da tela vazia: perguntas completas, com material e medidas, que a Dust responde na
// hora sem pedir mais nada. "O que é a Dust?" fica sempre; as outras 3 são sorteadas do banco a
// cada vez que a página abre. Tocar só escreve a pergunta na caixa (a pessoa ajusta e envia). No cliente, nada de preço (a tela do cliente não orça).
// Pode acrescentar perguntas: [rótulo curto do botão, pergunta completa que vai para a Dust].
const BANCO_SUGESTOES = {
  equipe: [
    ["Que barra eu compro?", "Que barra de aço SAE 1045 eu compro para um eixo Ø48 x 200 mm?"],
    ["Barra para um pino", "Que barra trefilada de aço SAE 1020 eu compro para um pino Ø25 mm?"],
    ["Peso de uma chapa", "Quanto pesa uma chapa de aço SAE 1020 de 1000 x 500 x 10 mm?"],
    ["Peso de um tarugo", "Quanto pesa um tarugo de alumínio 6351 Ø80 x 500 mm?"],
    ["Como baixar o custo?", "Como deixar uma peça usinada mais barata sem perder qualidade?"],
    ["Lote maior, preço menor?", "Por que um lote maior baixa o preço de cada peça?"],
    ["H7 ou h7?", "Qual a diferença entre H7 e h7 num desenho?"],
    ["Trefilada ou laminada?", "Qual a diferença entre barra trefilada e barra laminada?"],
    ["Por que o inox demora?", "Por que o inox demora mais para usinar que o aço carbono?"],
    ["O que é Ra 0,8?", "O que significa Ra 0,8 num desenho e o que muda na usinagem?"],
    ["Orçar um eixo de exemplo", "Orce 20 eixos de aço SAE 1045 Ø50 x 300 mm. Bruto: barra Ø2\" x 305 mm. Serra fita: setup 0,2 h e 0,1 h por peça. Torno CNC: setup 1,5 h e 0,4 h por peça."],
  ],
  cliente: [
    ["O que mandar para orçar?", "O que eu preciso mandar para pedir um orçamento de usinagem?"],
    ["Peso de uma barra", "Quanto pesa uma barra redonda de aço SAE 1045, Ø50 x 1000 mm?"],
    ["Peso de uma chapa", "Quanto pesa uma chapa de aço SAE 1020 de 500 x 500 x 6 mm?"],
    ["1020 ou 1045?", "Qual a diferença entre o aço SAE 1020 e o SAE 1045?"],
    ["Inox 304 ou 316?", "Qual a diferença entre inox 304 e inox 316?"],
    ["O que é tecnil?", "O que é tecnil e para que ele serve?"],
    ["De que barra sai meu eixo?", "De que barra sai um eixo de aço SAE 1045 com Ø48 mm?"],
    ["O que é tolerância?", "O que é tolerância num desenho de peça?"],
    ["Peça pela amostra", "O que é fazer uma peça pela amostra?"],
    ["Alumínio para usinar", "Qual alumínio é bom para peças usinadas de uso geral?"],
  ],
};
const sortear = (lista) => lista.map((item) => [Math.random(), item]).sort((a, b) => a[0] - b[0]).map(([, item]) => item);
const TEXTOS_SUGESTOES = [
  ["O que é a Dust?", tela === "equipe" ? "O que é a Dust AI e como ela ajuda a equipe?" : "O que é a Dust AI e como ela me ajuda?"],
  ...sortear(BANCO_SUGESTOES[tela]).slice(0, 3),
];
TEXTOS_SUGESTOES.forEach(([rotulo, texto]) => {
  const item = document.createElement("li");
  const botao = document.createElement("button");
  botao.type = "button";
  botao.textContent = rotulo;
  botao.addEventListener("click", () => {
    // só escreve na caixa: a pessoa troca as medidas pelas da peça dela e envia quando quiser
    campo.value = texto;
    ajustarAltura();
    campo.focus();
    campo.setSelectionRange(texto.length, texto.length);
  });
  item.append(botao);
  sugestoes.append(item);
});

let historico = [];      // [{ papel: "usuario" | "assistente", texto: "..." }]
let esperando = false;   // true enquanto aguarda a resposta do servidor

// Mostra na tela qual motor está ligado (ex.: "modo simulado")
fetch("/api/status")
  .then((r) => r.json())
  .then((dados) => {
    const selos = {
      simulado: ["modo simulado", "Respostas por regras fixas, sem IA."],
      gemini: ["Gemini (teste)", "Plano grátis do Google: as conversas podem ser usadas pelo Google. Use só dados de teste."],
    };
    const [texto, dica] = selos[dados.motor] || [dados.motor, ""];
    seloMotor.textContent = texto;
    seloMotor.title = dica;
    seloMotor.hidden = false;
  })
  .catch(() => {});

function adicionarBalao(texto, tipo) {
  mudarEstado("conversa");
  const balao = document.createElement("div");
  balao.className = `mensagem mensagem-${tipo}`;
  balao.textContent = texto; // textContent (e não innerHTML) evita injeção de código
  conversa.appendChild(balao);
  conversa.scrollTop = conversa.scrollHeight;
  return balao;
}

/*
  Formatação simples das respostas da IA (o "markdown" que ela usa):
  **negrito**, ### títulos, listas com * ou -, `código` e linhas ---.
  SEGURANÇA: primeiro "desarmamos" o texto (escapar < > & "), e só depois
  colocamos as nossas próprias marcações. Assim a IA nunca injeta código na página.
*/
function escaparHtml(texto) {
  return texto
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatarResposta(texto) {
  return escaparHtml(texto)
    .split("\n")
    .map((linha) => {
      if (/^\s*-{3,}\s*$/.test(linha)) return "";                          // --- vira linha em branco
      const titulo = linha.match(/^\s*#{1,6}\s+(.*)$/);
      if (titulo) return `<strong class="titulo">${titulo[1].replace(/\*\*/g, "")}</strong>`;
      return linha.replace(/^(\s*)[*-]\s+/, "$1• ");                       // * item  ->  • item
    })
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")                                             // no máximo 1 linha vazia
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/R\$ (?=\d)/g, () => "R$&nbsp;")                              // "R$" nunca separado do número
    .trim();
}

// Espaço que não quebra linha entre "R$" e o número (para texto puro).
// A substituição é uma função de propósito: num texto comum, "$&" teria significado especial.
function juntarReais(texto) {
  return texto.replace(/R\$ (?=\d)/g, () => "R$ ");
}

// Bloco "Memória de cálculo" dentro do balão (textContent: nada de código injetado)
function adicionarMemoria(balao, calculo) {
  const bloco = document.createElement("section");
  bloco.className = "memoria-calculo";
  bloco.setAttribute("aria-label", "Memória de cálculo");
  const titulo = document.createElement("p");
  titulo.className = "memoria-titulo";
  titulo.textContent = "Memória de cálculo · feita pela calculadora";
  const conta = document.createElement("pre");
  conta.textContent = juntarReais(calculo);
  bloco.append(titulo, conta);
  balao.appendChild(bloco);
}

// Preço do orçamento em destaque (os números vêm da calculadora, não do texto da IA)
const reais = (valor) => valor.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
function adicionarPreco(balao, orcamento) {
  const bloco = document.createElement("p");
  bloco.className = "preco-orcamento";
  const peca = document.createElement("span");
  peca.className = "preco-peca";
  peca.textContent = `${orcamento.descricao_peca} · ${orcamento.quantidade} pç`;
  const total = document.createElement("span");
  total.className = "preco-valor";
  total.textContent = reais(orcamento.preco_total);
  const unitario = document.createElement("span");
  unitario.className = "preco-unitario";
  unitario.textContent = `${reais(orcamento.preco_unitario)} por peça`;
  bloco.append(peca, total, unitario);
  balao.append(bloco);
}

// Bloco "Para orçar": o que o pedido já tem e o que falta (a lista vem do código, não da IA)
function adicionarConferencia(balao, conferencia) {
  const bloco = document.createElement("section");
  bloco.className = "memoria-calculo conferencia";
  bloco.setAttribute("aria-label", "O que falta para orçar");
  const titulo = document.createElement("p");
  titulo.className = "memoria-titulo";
  titulo.textContent = "Para orçar · conferido pelo sistema";
  bloco.append(titulo);
  [["Falta", conferencia.falta, "falta"], ["Já tenho", conferencia.tenho, "tenho"]].forEach(([rotulo, itens, classe]) => {
    if (!itens || !itens.length) return;
    const subtitulo = document.createElement("p");
    subtitulo.className = `conferencia-rotulo ${classe}`;
    subtitulo.textContent = rotulo;
    const lista = document.createElement("ul");
    lista.className = classe;
    itens.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      lista.append(li);
    });
    bloco.append(subtitulo, lista);
  });
  balao.appendChild(bloco);
}

// --- Proposta: a equipe confere a conta, aprova e sai a página da proposta (PDF) ---

function criarCampo(rotulo, nome, exemplo = "", multilinha = false) {
  const label = document.createElement("label");
  label.className = "campo-proposta";
  const texto = document.createElement("span");
  texto.textContent = rotulo;
  const entrada = document.createElement(multilinha ? "textarea" : "input");
  entrada.name = nome;
  entrada.maxLength = multilinha ? 1000 : 200;
  if (multilinha) entrada.rows = 2;
  else entrada.dataset.obrigatorio = rotulo;  // cliente, prazo e pagamento; o servidor confere de novo
  entrada.placeholder = exemplo;
  label.append(texto, entrada);
  return label;
}

// "Proposta aprovada" com o link para abrir (também numa conversa salva que é reaberta)
function propostaPronta(proposta) {
  const pronto = document.createElement("p");
  pronto.className = "proposta-pronta";
  const link = document.createElement("a");
  link.href = proposta.endereco;
  link.target = "_blank";
  link.rel = "noopener";
  link.textContent = `Abrir proposta nº ${String(proposta.numero).padStart(4, "0")} (salvar em PDF)`;
  pronto.append("Proposta aprovada. ", link);
  return pronto;
}

function adicionarAprovacao(balao, orcamento) {
  const area = document.createElement("div");
  area.className = "aprovar";
  balao.append(area);
  if (orcamento.proposta) {  // já aprovado: mostra a proposta em vez do botão (não gera duas vezes)
    area.append(propostaPronta(orcamento.proposta));
    return;
  }
  const abrir = document.createElement("button");
  abrir.type = "button";
  abrir.className = "botao-secundario";
  abrir.textContent = "Aprovar e gerar proposta";
  area.append(abrir);

  abrir.addEventListener("click", () => {
    const form = document.createElement("form");
    form.className = "form-proposta";
    form.noValidate = true;  // a própria tela explica o que falta, em vez do balão do navegador
    const dica = document.createElement("p");
    dica.className = "dica-proposta";
    dica.setAttribute("aria-live", "polite");
    dica.textContent = "Preço e quantidade vêm da calculadora. Só as observações são opcionais.";
    const botoes = document.createElement("div");
    botoes.className = "botoes-proposta";
    const gerar = document.createElement("button");
    gerar.type = "submit";
    gerar.className = "botao-enviar";
    gerar.textContent = "Gerar proposta";
    const cancelar = document.createElement("button");
    cancelar.type = "button";
    cancelar.className = "botao-secundario";
    cancelar.textContent = "Cancelar";
    botoes.append(gerar, cancelar);
    form.append(dica, criarCampo("Cliente", "cliente", "Ex.: Metalúrgica Silva Ltda."),
      criarCampo("Prazo de entrega", "prazo", "Ex.: 15 dias úteis após o pedido"),
      criarCampo("Pagamento", "pagamento", "Ex.: 28 dias, boleto"),
      criarCampo("Observações", "observacoes", "", true), botoes);
    area.replaceChildren(form);
    form.querySelector("input").focus();

    cancelar.addEventListener("click", () => area.replaceChildren(abrir));
    form.addEventListener("submit", async (evento) => {
      evento.preventDefault();
      const vazios = [...form.querySelectorAll("[data-obrigatorio]")].filter((c) => !c.value.trim());
      form.querySelectorAll("[data-obrigatorio]").forEach((c) => c.setAttribute("aria-invalid", vazios.includes(c)));
      if (vazios.length) {
        const nomes = vazios.map((c) => c.dataset.obrigatorio);
        const lista = nomes.length > 1 ? `${nomes.slice(0, -1).join(", ")} e ${nomes.at(-1)}` : nomes[0];
        dica.textContent = `Falta preencher: ${lista}. Escreva no campo marcado em vermelho e clique em "Gerar proposta" de novo.`;
        dica.classList.add("erro-proposta");
        vazios[0].focus();
        return;
      }
      gerar.disabled = true;
      const campos = Object.fromEntries(new FormData(form));
      try {
        const resposta = await fetch("/api/propostas", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ item: orcamento, ...campos }),
        });
        if (resposta.status === 422) {
          gerar.disabled = false;
          dica.textContent = "Algum campo está vazio ou grande demais. Confira cliente, prazo e pagamento e clique em \"Gerar proposta\" de novo.";
          dica.classList.add("erro-proposta");
          return;
        }
        if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
        const dados = await resposta.json();
        marcarAprovado(orcamento, { numero: dados.numero, endereco: dados.endereco });
        area.replaceChildren(propostaPronta(orcamento.proposta));
        area.querySelector("a").focus();
      } catch (erro) {
        console.error(erro);
        gerar.disabled = false;
        dica.textContent = "Não consegui falar com o servidor da Dust. Confira se ele está ligado e clique em \"Gerar proposta\" de novo.";
        dica.classList.add("erro-proposta");
      }
    });
  });
}

// --- Anexos (foto e PDF) -----------------------------------------------------

function paraBase64(blob) {
  return new Promise((resolve, reject) => {
    const leitor = new FileReader();
    leitor.onload = () => resolve(leitor.result.split(",")[1]); // tira o "data:...;base64,"
    leitor.onerror = () => reject(new Error("Não consegui ler o arquivo."));
    leitor.readAsDataURL(blob);
  });
}

// Foto: reduz para no máximo 2000 px e converte para JPEG (de ~4 MB para algumas centenas de KB).
async function prepararArquivo(arquivo) {
  if (arquivo.type === "application/pdf") {
    if (arquivo.size > TAMANHO_MAXIMO_PDF) throw new Error(`${arquivo.name}: o PDF passa de 5 MB.`);
    return { nome: arquivo.name, tipo: arquivo.type, dados: await paraBase64(arquivo) };
  }
  if (!arquivo.type.startsWith("image/")) throw new Error(`${arquivo.name}: mande foto (JPG, PNG) ou PDF.`);
  const imagem = await createImageBitmap(arquivo);
  const escala = Math.min(1, LADO_MAXIMO_FOTO / Math.max(imagem.width, imagem.height));
  const tela = document.createElement("canvas");
  tela.width = Math.round(imagem.width * escala);
  tela.height = Math.round(imagem.height * escala);
  const pincel = tela.getContext("2d");
  pincel.fillStyle = "#fff"; // PNG com fundo transparente ficaria preto no JPEG
  pincel.fillRect(0, 0, tela.width, tela.height);
  pincel.drawImage(imagem, 0, 0, tela.width, tela.height);
  const jpeg = await new Promise((resolve) => tela.toBlob(resolve, "image/jpeg", 0.88));
  return { nome: arquivo.name.replace(/\.[^.]+$/, "") + ".jpg", tipo: "image/jpeg", dados: await paraBase64(jpeg) };
}

function anexosNaConversa() {
  return historico.reduce((total, m) => total + (m.anexos ? m.anexos.length : 0), 0) + pendentes.length;
}

function mostrarPendentes() {
  listaPendentes.replaceChildren();
  pendentes.forEach((anexo, indice) => {
    const item = document.createElement("div");
    item.className = "anexo-pendente";
    if (anexo.tipo.startsWith("image/")) {
      const miniatura = document.createElement("img");
      miniatura.src = `data:${anexo.tipo};base64,${anexo.dados}`;
      miniatura.alt = "";
      item.append(miniatura);
    }
    const nome = document.createElement("span");
    nome.textContent = anexo.nome;
    const remover = document.createElement("button");
    remover.type = "button";
    remover.textContent = "×";
    remover.setAttribute("aria-label", `Remover ${anexo.nome}`);
    remover.addEventListener("click", () => {
      pendentes.splice(indice, 1);
      mostrarPendentes();
    });
    item.append(nome, remover);
    listaPendentes.append(item);
  });
  areaPendentes.hidden = pendentes.length === 0;
  botaoAnexar.disabled = anexosNaConversa() >= MAXIMO_ANEXOS;
}

// Arquivos dentro do balão da pessoa: a foto aparece, o PDF vira uma etiqueta com o nome.
// Numa conversa salva não há o arquivo (só o nome): a foto também vira etiqueta.
function mostrarAnexosNoBalao(balao, anexos) {
  const area = document.createElement("div");
  area.className = "anexos-balao";
  anexos.forEach((anexo) => {
    if (anexo.tipo.startsWith("image/") && anexo.dados) {
      const imagem = document.createElement("img");
      imagem.src = `data:${anexo.tipo};base64,${anexo.dados}`;
      imagem.alt = `Arquivo enviado: ${anexo.nome}`;
      area.append(imagem);
    } else {
      const etiqueta = document.createElement("span");
      etiqueta.className = "anexo-pdf";
      etiqueta.textContent = `${anexo.tipo === "application/pdf" ? "PDF" : "Foto"} · ${anexo.nome}`;
      area.append(etiqueta);
    }
  });
  balao.append(area);
}

botaoAnexar.addEventListener("click", () => campoArquivo.click());

async function adicionarArquivos(arquivos) {
  const problemas = [];
  for (const arquivo of arquivos) {
    if (anexosNaConversa() >= MAXIMO_ANEXOS) {
      problemas.push(`No máximo ${MAXIMO_ANEXOS} arquivos por conversa.`);
      break;
    }
    try {
      pendentes.push(await prepararArquivo(arquivo));
    } catch (erro) {
      problemas.push(erro.message || `${arquivo.name}: não consegui abrir este arquivo.`);
    }
  }
  mostrarPendentes();
  if (problemas.length) adicionarBalao(problemas.join(" "), "erro");
}

campoArquivo.addEventListener("change", async () => {
  const arquivos = Array.from(campoArquivo.files);
  campoArquivo.value = ""; // permite escolher o mesmo arquivo de novo
  await adicionarArquivos(arquivos);
});

// Ctrl+V de uma imagem (print, imagem copiada) vira anexo; texto colado continua normal.
document.addEventListener("paste", (evento) => {
  const arquivos = Array.from(evento.clipboardData?.files || []);
  if (!arquivos.length) return;
  evento.preventDefault();
  adicionarArquivos(arquivos);
});

function ajustarAltura() {
  campo.style.height = "auto";
  const borda = campo.offsetHeight - campo.clientHeight; // a borda também conta na altura
  campo.style.height = `${campo.scrollHeight + borda}px`;
  // Passou da altura máxima (40% da tela)? Aí sim mostra a barra de rolagem.
  campo.style.overflowY = campo.scrollHeight > campo.clientHeight + 1 ? "auto" : "hidden";
}

// "Dust está pensando": três grãos de poeira subindo (o texto fica para leitores de tela).
// Guardados para comparar: ?pensando=pontos (bolinhas) e ?pensando=texto (o texto piscando, o de antes).
const PENSANDO = '<span class="pensando" aria-hidden="true"><i></i><i></i><i></i></span>' +
  '<span class="pensando-texto so-leitor">Dust está pensando…</span>';

// A IA precisa "lembrar" da conta na próxima mensagem: a memória vai junto no histórico.
function textoParaHistorico(dados) {
  return [dados.resposta, ...(dados.calculos || []).map((c) => `Memória de cálculo (calculadora):\n${c}`)].join("\n\n");
}

// Resposta da Dust no balão: texto, preço, memória de cálculo, aprovar proposta e o que falta
function mostrarResposta(balao, dados) {
  balao.classList.remove("digitando");
  balao.innerHTML = formatarResposta(dados.resposta); // seguro: o texto foi escapado antes
  const orcamentos = dados.orcamentos || [];
  orcamentos.forEach((orcamento) => adicionarPreco(balao, orcamento));
  (dados.calculos || []).forEach((calculo) => adicionarMemoria(balao, calculo));
  orcamentos.forEach((orcamento) => adicionarAprovacao(balao, orcamento));
  if (dados.conferencia) adicionarConferencia(balao, dados.conferencia);
}

async function enviar(texto, anexos) {
  esperando = true;
  botaoEnviar.disabled = true;

  historico.push({ papel: "usuario", texto, anexos });
  const balao = adicionarBalao(texto, "usuario");
  if (anexos.length) mostrarAnexosNoBalao(balao, anexos);
  const aguarde = adicionarBalao("", "assistente");
  aguarde.classList.add("digitando");
  aguarde.innerHTML = PENSANDO;

  try {
    const resposta = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ historico, tela }),
    });
    if (resposta.status === 422 && anexos.length) {
      throw new Error("Não consegui aceitar o arquivo. Mande foto (JPG, PNG) ou PDF de até 5 MB, no máximo 3 por conversa.");
    }
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);

    const dados = await resposta.json();
    historico.push({ papel: "assistente", texto: textoParaHistorico(dados) });
    mostrarResposta(aguarde, dados);
    guardarTroca(texto, anexos, dados);
  } catch (erro) {
    console.error(erro);
    // Tira a pergunta que falhou do histórico e devolve os arquivos, para poder tentar de novo
    historico.pop();
    pendentes = anexos.concat(pendentes);
    mostrarPendentes();
    aguarde.className = "mensagem mensagem-erro";
    aguarde.textContent = erro.message.startsWith("Não consegui aceitar")
      ? erro.message
      : "Não consegui falar com o servidor da Dust AI. Confira se ele está rodando e tente de novo.";
  } finally {
    esperando = false;
    botaoEnviar.disabled = false;
    conversa.scrollTop = conversa.scrollHeight;
    campo.focus();
  }
}

formulario.addEventListener("submit", (evento) => {
  evento.preventDefault();
  const texto = campo.value.trim();
  if ((!texto && !pendentes.length) || esperando) return;
  const anexos = pendentes;
  pendentes = [];
  mostrarPendentes();
  campo.value = "";
  ajustarAltura();
  enviar(texto, anexos);
});

// Enter envia; Shift+Enter pula linha
campo.addEventListener("keydown", (evento) => {
  if (evento.key === "Enter" && !evento.shiftKey && !evento.isComposing) {
    evento.preventDefault();
    formulario.requestSubmit();
  }
});
campo.addEventListener("input", ajustarAltura);

function limparConversa() {
  historico = [];
  pendentes = [];
  mostrarPendentes();
  conversa.querySelectorAll(".mensagem").forEach((el) => el.remove());
}

function novaConversa() {
  if (esperando) return;
  limparConversa();
  atual = null;
  mostrarSalvas();
  mudarEstado("inicio");
  campo.value = "";
  ajustarAltura();
  campo.focus();
}
botaoNova.addEventListener("click", () => { novaConversa(); abrirLateral(false); });

// --- Conversas salvas (lateral esquerda; no celular abre pelo botão do topo) ---
// shortcut: ficam só neste navegador (localStorage, uns 5 MB), sem as fotos e PDFs (só o nome);
// com login, passar para o servidor para a equipe ver de qualquer computador.
const CHAVE_SALVAS = `dust-conversas-${tela}`;  // cliente e equipe não se misturam
const MAXIMO_SALVAS = 50;
const lateral = document.getElementById("lateral");
const listaSalvas = document.getElementById("lista-conversas");
const avisoVazia = document.getElementById("lateral-vazia");
const botaoConversas = document.getElementById("botao-conversas");
let atual = null;  // a conversa aberta: { id, titulo, atualizada, mensagens }

function lerSalvas() {
  try {
    return JSON.parse(localStorage.getItem(CHAVE_SALVAS)) || [];
  } catch {
    return [];  // navegador sem localStorage ou dado estragado: começa vazio
  }
}

function gravarSalvas(lista) {
  // navegador cheio: tenta de novo guardando só as mais novas (as mais antigas saem)
  for (let n = Math.min(lista.length, MAXIMO_SALVAS); n >= 0; n = n ? Math.floor(n / 2) : -1) {
    try {
      localStorage.setItem(CHAVE_SALVAS, JSON.stringify(lista.slice(0, n)));
      break;
    } catch { /* tenta com menos */ }
  }
  mostrarSalvas();
}

// Cada pergunta respondida entra na conversa aberta, que sobe para o topo da lista
function guardarTroca(texto, anexos, dados) {
  if (!atual) {
    const titulo = texto || anexos.map((a) => a.nome).join(", ");
    atual = { id: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
              titulo: titulo.slice(0, 80), mensagens: [] };
  }
  atual.mensagens.push(
    { papel: "usuario", texto, arquivos: anexos.map(({ nome, tipo }) => ({ nome, tipo })) },
    { papel: "assistente", resposta: dados.resposta, calculos: dados.calculos || [],
      orcamentos: dados.orcamentos || [], conferencia: dados.conferencia || null },
  );
  atual.atualizada = new Date().toISOString();
  gravarSalvas([atual, ...lerSalvas().filter((c) => c.id !== atual.id)]);
}

// O orçamento aprovado guarda o número da proposta na conversa salva: ao reabrir, não aparece o botão de novo.
// (Se a pessoa trocou de conversa antes de a aprovação voltar, essa outra não é regravada.)
function marcarAprovado(orcamento, proposta) {
  orcamento.proposta = proposta;
  if (atual && atual.mensagens.some((m) => (m.orcamentos || []).includes(orcamento))) {
    gravarSalvas([atual, ...lerSalvas().filter((c) => c.id !== atual.id)]);
  }
}

function abrirSalva(id) {
  const salva = lerSalvas().find((c) => c.id === id);
  if (esperando || !salva) return;
  limparConversa();
  atual = salva;
  for (const m of salva.mensagens) {
    if (m.papel === "usuario") {
      const balao = adicionarBalao(m.texto, "usuario");
      if (m.arquivos.length) mostrarAnexosNoBalao(balao, m.arquivos);
      // o arquivo não foi guardado: a Dust fica sabendo que ele existiu (e já escreveu o que leu nele)
      const nota = m.arquivos.map((a) => `[Arquivo enviado antes: ${a.nome}]`).join("\n");
      historico.push({ papel: "usuario", texto: [m.texto, nota].filter(Boolean).join("\n") });
    } else {
      mostrarResposta(adicionarBalao("", "assistente"), m);
      historico.push({ papel: "assistente", texto: textoParaHistorico(m) });
    }
  }
  mostrarSalvas();
  abrirLateral(false);
  campo.focus();
}

// Grupos da lista, como em outros chats: Hoje, Ontem, Últimos 7 dias, Mais antigas
function grupoDe(iso) {
  const dia = (data) => new Date(data.getFullYear(), data.getMonth(), data.getDate());
  const dias = Math.round((dia(new Date()) - dia(new Date(iso))) / 864e5);
  return dias <= 0 ? "Hoje" : dias === 1 ? "Ontem" : dias < 7 ? "Últimos 7 dias" : "Mais antigas";
}

const quando = (iso) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

function mostrarSalvas() {
  const salvas = lerSalvas();
  avisoVazia.hidden = salvas.length > 0;
  const grupos = new Map();  // na ordem da lista: as mais novas primeiro
  for (const c of salvas) {
    const nome = grupoDe(c.atualizada);
    if (!grupos.has(nome)) grupos.set(nome, []);
    grupos.get(nome).push(c);
  }
  listaSalvas.replaceChildren(...[...grupos].flatMap(([nome, conversas]) => {
    const titulo = document.createElement("h2");
    titulo.className = "lateral-grupo";
    titulo.textContent = nome;
    const lista = document.createElement("ul");
    lista.append(...conversas.map(itemSalvo));
    return [titulo, lista];
  }));
}

function itemSalvo(c) {
  const item = document.createElement("li");
  const abrir = document.createElement("button");
  abrir.type = "button";
  abrir.className = "salva-abrir";
  abrir.textContent = c.titulo;
  abrir.title = `${c.titulo} · ${quando(c.atualizada)}`;
  if (atual && atual.id === c.id) abrir.setAttribute("aria-current", "true");
  abrir.addEventListener("click", () => abrirSalva(c.id));
  const apagar = document.createElement("button");
  apagar.type = "button";
  apagar.className = "salva-apagar";
  apagar.textContent = "×";
  apagar.setAttribute("aria-label", `Apagar a conversa: ${c.titulo}`);
  apagar.addEventListener("click", () => {
    if (!confirm(`Apagar a conversa "${c.titulo}"? Não dá para desfazer.`)) return;
    const apagouAberta = atual && atual.id === c.id;
    gravarSalvas(lerSalvas().filter((s) => s.id !== c.id));
    if (apagouAberta) novaConversa();
  });
  item.append(abrir, apagar);
  return item;
}

// No celular a lista é uma gaveta: abre pelo botão do topo, fecha no fundo escuro, no × ou com Esc
function abrirLateral(abrir) {
  const estava = document.documentElement.classList.contains("lateral-aberta");
  document.documentElement.classList.toggle("lateral-aberta", abrir);
  botaoConversas.setAttribute("aria-expanded", String(abrir));
  if (abrir) (lateral.querySelector("[aria-current]") || lateral.querySelector("button")).focus();
  else if (estava && lateral.contains(document.activeElement)) botaoConversas.focus();
}
// No computador a lista fica aberta ao lado; o × a recolhe e o botão do topo a traz de volta
const telaLarga = matchMedia("(min-width: 960px)");
function recolherLateral(recolher) {
  document.documentElement.classList.toggle("lateral-recolhida", recolher);
  botaoConversas.setAttribute("aria-expanded", String(!recolher));
  (recolher ? botaoConversas : botaoNova).focus();
}
botaoConversas.addEventListener("click", () => telaLarga.matches ? recolherLateral(false) : abrirLateral(true));
document.getElementById("fechar-lateral").addEventListener("click",
  () => telaLarga.matches ? recolherLateral(true) : abrirLateral(false));
document.getElementById("fundo-lateral").addEventListener("click", () => abrirLateral(false));
document.addEventListener("keydown", (evento) => {
  if (evento.key === "Escape" && document.documentElement.classList.contains("lateral-aberta")) abrirLateral(false);
});
mostrarSalvas();
