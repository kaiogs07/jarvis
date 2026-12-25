// Ícones do Jarvis: grade 24×24, traço 1,5, pontas arredondadas, sem preenchimento.
// O React usa este mapa direto; scripts/copiar-estilo.mjs gera icones.svg (sprite) para o HTML puro.

export const ICONES: Record<string, string> = {
  mao: '<path d="M8.5 12V5.5a1.5 1.5 0 0 1 3 0V11"/><path d="M11.5 10.5V4a1.5 1.5 0 0 1 3 0v6.5"/><path d="M14.5 10.5V6a1.5 1.5 0 0 1 3 0v8a7 7 0 0 1-7 7h-.6a6 6 0 0 1-4.9-2.6l-2.3-3.5a1.6 1.6 0 0 1 2.6-1.8L8.5 15"/>',
  nucleo:
    '<circle cx="12" cy="12" r="2.6"/><ellipse cx="12" cy="12" rx="9.5" ry="3.6" transform="rotate(-28 12 12)"/><ellipse cx="12" cy="12" rx="9.5" ry="3.6" transform="rotate(32 12 12)" opacity=".5"/>',
  clima:
    '<path d="M8 4.5V3M3.5 8.5H2M4.6 5.1 3.5 4M12.4 5.1l1.1-1.1"/><path d="M5.2 11.5A4 4 0 1 1 12 7.6"/><path d="M8.5 20h8.25a3.75 3.75 0 0 0 .6-7.45 5 5 0 0 0-9.6 1.2A3.15 3.15 0 0 0 8.5 20Z"/>',
  sol: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
  lua: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/>',
  chuva:
    '<path d="M7 15.5a4 4 0 0 1 .4-8A5.5 5.5 0 0 1 18 8.6a3.5 3.5 0 0 1-.5 6.9"/><path d="m9 18-1 2.5M13 18l-1 2.5M17 18l-1 2.5"/>',
  agenda: '<rect x="3.5" y="5" width="17" height="15.5" rx="3.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  email: '<rect x="3" y="5.5" width="18" height="13" rx="3"/><path d="m4 7.5 8 5.5 8-5.5"/>',
  noticias: '<rect x="3.5" y="4" width="17" height="16" rx="3"/><path d="M7.5 8.5h9M7.5 12h9M7.5 15.5h5"/>',
  caderno: '<path d="M6 3.5h10.5A2.5 2.5 0 0 1 19 6v12a2.5 2.5 0 0 1-2.5 2.5H6z"/><path d="M6 3.5v17M9.5 8h6M9.5 11.5h6"/>',
  hardware:
    '<rect x="6" y="6" width="12" height="12" rx="2.5"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
  consumo: '<path d="M4.2 17.5a8.5 8.5 0 1 1 15.6 0"/><path d="m12 13.5 3.5-4"/><circle cx="12" cy="13.5" r="1.2"/>',
  saude: '<path d="M3 12h3.5l2-5 4 10 2.5-6.5 1.5 1.5H21"/>',
  camera:
    '<path d="M4 8.5A2.5 2.5 0 0 1 6.5 6h1.8l1.4-2h4.6l1.4 2h1.8A2.5 2.5 0 0 1 20 8.5v8a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 16.5z"/><circle cx="12" cy="12.5" r="3.5"/>',
  impressora: '<path d="M7 9V4h10v5"/><rect x="3.5" y="9" width="17" height="8" rx="2.5"/><path d="M7 14h10v6H7z"/>',
  financeiro: '<path d="M4 18 9.5 12.5l3.5 3.5L20 9"/><path d="M15 9h5v5"/>',
  ajustes: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  plugins:
    '<rect x="4" y="4" width="7" height="7" rx="2"/><rect x="13" y="4" width="7" height="7" rx="2"/><rect x="4" y="13" width="7" height="7" rx="2"/><path d="M16.5 13v7M13 16.5h7"/>',
  estacoes: '<rect x="3" y="4.5" width="18" height="12" rx="2.5"/><path d="M9 20h6M12 16.5V20"/>',
  layout: '<rect x="3.5" y="4" width="17" height="16" rx="3"/><path d="M9.5 4v16M9.5 11h11"/>',
  controles:
    '<rect x="3" y="5" width="18" height="6" rx="3"/><circle cx="15" cy="8" r="1.6"/><rect x="3" y="13" width="18" height="6" rx="3"/><circle cx="9" cy="16" r="1.6"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
  "mic-off":
    '<path d="M15 9.5V6a3 3 0 0 0-5.7-1.3M9 9v2a3 3 0 0 0 4.6 2.5"/><path d="M18.5 11a6.5 6.5 0 0 1-.9 3.3M5.5 11a6.5 6.5 0 0 0 10.4 5.2M12 17.5V21M4 4l16 16"/>',
  parar: '<rect x="6.5" y="6.5" width="11" height="11" rx="2.5"/>',
  enviar: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  busca: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  fechar: '<path d="m6.5 6.5 11 11M17.5 6.5l-11 11"/>',
  mais: '<path d="M12 5v14M5 12h14"/>',
  menos: '<path d="M5 12h14"/>',
  voltar: '<path d="M14.5 6 8.5 12l6 6"/>',
  avancar: '<path d="m9.5 6 6 6-6 6"/>',
  baixo: '<path d="m6 9.5 6 6 6-6"/>',
  cima: '<path d="m6 14.5 6-6 6 6"/>',
  externo:
    '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v3.5a2.5 2.5 0 0 1-2.5 2.5h-9A2.5 2.5 0 0 1 4 17.5v-9A2.5 2.5 0 0 1 6.5 6H10"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  alerta: '<path d="M10.3 4.3a2 2 0 0 1 3.4 0l7 12.2a2 2 0 0 1-1.7 3H5a2 2 0 0 1-1.7-3z"/><path d="M12 9.5v4M12 16.8v.2"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8v.2"/>',
  chave: '<circle cx="8" cy="15" r="4"/><path d="m11 12 8.5-8.5M16 7l2.5 2.5M14 9l2 2"/>',
  voz: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10.5v3"/>',
  idioma:
    '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.6 3.5 5.4 3.5 8.5s-1 5.9-3.5 8.5c-2.5-2.6-3.5-5.4-3.5-8.5s1-5.9 3.5-8.5Z"/>',
  celular: '<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 17.5h2"/>',
  qr: '<rect x="4" y="4" width="6" height="6" rx="1.5"/><rect x="14" y="4" width="6" height="6" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><path d="M14 14h2v2h-2zM18 18h2v2h-2zM14 19.5v.5M19.5 14h.5"/>',
  atalho:
    '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  energia: '<path d="M12 3.5v8"/><path d="M7 6.5a7.5 7.5 0 1 0 10 0"/>',
  "tela-cheia":
    '<path d="M4 9V5.5A1.5 1.5 0 0 1 5.5 4H9M15 4h3.5A1.5 1.5 0 0 1 20 5.5V9M20 15v3.5a1.5 1.5 0 0 1-1.5 1.5H15M9 20H5.5A1.5 1.5 0 0 1 4 18.5V15"/>',
  escuta:
    '<circle cx="12" cy="12" r="1.2"/><path d="M8.5 15.5a5 5 0 0 1 0-7M15.5 8.5a5 5 0 0 1 0 7M5.6 18.4a9 9 0 0 1 0-12.8M18.4 5.6a9 9 0 0 1 0 12.8"/>',
  toque:
    '<path d="M9 11V5.5a1.5 1.5 0 0 1 3 0V11"/><path d="M12 10.5V9a1.5 1.5 0 0 1 3 0v2"/><path d="M15 10.5a1.5 1.5 0 0 1 3 0V15a6 6 0 0 1-6 6h-.5a6 6 0 0 1-4.6-2.2l-2.6-3.3a1.6 1.6 0 0 1 2.4-2L9 15.5V11"/>',
  arquivo: '<path d="M13.5 3.5h-6A2.5 2.5 0 0 0 5 6v12a2.5 2.5 0 0 0 2.5 2.5h9A2.5 2.5 0 0 0 19 18V9z"/><path d="M13.5 3.5V9H19"/>',
  anexo:
    '<path d="m20 11.5-7.8 7.8a5 5 0 0 1-7.1-7.1l8.1-8.1a3.3 3.3 0 0 1 4.7 4.7l-8.1 8.1a1.7 1.7 0 0 1-2.4-2.4l7.4-7.4"/>',
  som: '<path d="M4 9.5v5h3.5l4.5 4v-13l-4.5 4z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>',
  "som-off": '<path d="M4 9.5v5h3.5l4.5 4v-13l-4.5 4z"/><path d="m16 9.5 5 5M21 9.5l-5 5"/>',
  pino: '<path d="M9 3.5h6M10 3.5v6l-3 3.5h10l-3-3.5v-6M12 13v7.5"/>',
  atualizar: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4h-4"/>',
  lixeira: '<path d="M4.5 7h15M10 3.5h4M6.5 7l.8 11.2a2.5 2.5 0 0 0 2.5 2.3h4.4a2.5 2.5 0 0 0 2.5-2.3L17.5 7"/>',
  editar: '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  memoria:
    '<path d="M9 4.5a3 3 0 0 0-3 3 3 3 0 0 0-1.5 5.5A3 3 0 0 0 7.5 18a2.5 2.5 0 0 0 4.5 1.5v-15A2.5 2.5 0 0 0 9 4.5Z"/><path d="M15 4.5a3 3 0 0 1 3 3 3 3 0 0 1 1.5 5.5 3 3 0 0 1-3 5 2.5 2.5 0 0 1-4.5 1.5"/>',
  usuario: '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
  conexao: '<path d="M9 3.5V8M15 3.5V8M6.5 8h11v3a5.5 5.5 0 0 1-11 0zM12 16.5v4"/>',
  relogio: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  cadeado: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
  olho: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/>',
  rosto:
    '<path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2"/><path d="M9 9.5v1M15 9.5v1M12 9.5v4h-1M9.5 16a3.5 3.5 0 0 0 5 0"/>',
  brilho:
    '<path d="M12 3.5 13.8 9a2 2 0 0 0 1.2 1.2l5.5 1.8-5.5 1.8a2 2 0 0 0-1.2 1.2L12 20.5 10.2 15a2 2 0 0 0-1.2-1.2L3.5 12 9 10.2A2 2 0 0 0 10.2 9z"/>',
  comando: '<path d="m5 7.5 4.5 4.5L5 16.5M12 17h7"/>',
  conversa: '<path d="M20 11.5a7.5 7.5 0 0 1-11 6.6L4 19.5l1.4-4.5A7.5 7.5 0 1 1 20 11.5Z"/>',
  registro: '<path d="M8 6.5h12M8 12h12M8 17.5h12M4 6.5h.01M4 12h.01M4 17.5h.01"/>',
  bandeira: '<path d="M5 21V4.5M5 4.5h11l-2 4 2 4H5"/>',
  gostei: '<path d="M7.5 10.5v9h-3v-9zM7.5 10.5l4-7a2 2 0 0 1 2.5 2.4l-.9 3.6h5.4a2 2 0 0 1 2 2.4l-1.4 6.5a2 2 0 0 1-2 1.6H7.5"/>',
  "menos-disso":
    '<path d="M7.5 13.5v-9h-3v9zM7.5 13.5l4 7a2 2 0 0 0 2.5-2.4l-.9-3.6h5.4a2 2 0 0 0 2-2.4l-1.4-6.5a2 2 0 0 0-2-1.6H7.5"/>',
  play: '<path d="M8 5.5v13l10.5-6.5z"/>',
  pausa: '<path d="M8.5 5.5v13M15.5 5.5v13"/>',
  minimizar: '<path d="M6 12h12"/>',
  maximizar: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  restaurar: '<rect x="5" y="8.5" width="10.5" height="10.5" rx="2"/><path d="M8.5 5.5h8A2.5 2.5 0 0 1 19 8v8"/>',
  teclado: '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.01M10 10h.01M14 10h.01M17.5 10h.01M8 14.5h8"/>',
  copiar:
    '<rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6.5A2.5 2.5 0 0 0 13.5 4h-7A2.5 2.5 0 0 0 4 6.5v7A2.5 2.5 0 0 0 6.5 16H8"/>',
  video: '<rect x="3" y="6" width="13" height="12" rx="2.5"/><path d="m16 10.5 5-3v9l-5-3"/>',
  baixar: '<path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/>',
  enviar_arquivo: '<path d="M12 16V5M7 9.5l5-5 5 5M5 20h14"/>',
  cifra: '<path d="M12 3.5 5 6.5v5c0 4.4 3 8 7 9 4-1 7-4.6 7-9v-5z"/><path d="m9 12 2 2 4-4"/>',
  casa: '<path d="M4 11 12 4l8 7v8a1.5 1.5 0 0 1-1.5 1.5H5.5A1.5 1.5 0 0 1 4 19z"/><path d="M9.5 20.5v-6h5v6"/>',
  dados: '<ellipse cx="12" cy="6" rx="7.5" ry="2.8"/><path d="M4.5 6v12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8V6M4.5 12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8"/>',
  tarefa: '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
};

export type NomeIcone = keyof typeof ICONES;

/** SVG inline como texto: serve ao HTML puro e a testes. */
export function svgIcone(nome: string, classe = "v-icone"): string {
  const corpo = ICONES[nome] ?? ICONES.info;
  return `<svg class="${classe}" viewBox="0 0 24 24" aria-hidden="true">${corpo}</svg>`;
}
