// CB999 Guard — impede leitura de .env e bloqueia `git add` acidental em REFERÊNCIAS/
// (proteção contra copyright e binários pesados). Ver CEREBRO/UPDATE.MD [UPD-002]:
// export `default` em V2 (setup + ctx.tool.hook) + export legado V1 do AMBIENTE-BARDO-DEV.MD.

function semAcento(texto) {
  return String(texto).normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

function verificar(tool, args) {
  const texto = semAcento(String(args.filePath || args.path || args.command || args.cmd || ""));
  const comando = semAcento(String(args.command || args.cmd || ""));
  const ehLeitura = tool === "read";
  const ehShell = tool === "bash" || tool === "shell";
  if (ehLeitura && texto.toLowerCase().includes(".env")) {
    throw new Error("CB999 Guard: leitura de .env bloqueada.");
  }
  if (ehShell && comando.includes("git add") && texto.includes("REFERENCIAS")) {
    throw new Error("CB999 Guard: proibido versionar áudios originais de REFERÊNCIAS/ no GitHub!");
  }
}

// V2: Plugin.define/setup registra ctx.tool.hook("execute.before", event)
export default {
  id: "cb999.guard",
  async setup(ctx) {
    await ctx.tool.hook("execute.before", (event) => {
      verificar(String(event.tool || ""), event.input || {});
    });
  },
  // Compat. V1 (mesma carga do template original do documento)
  async server() {
    return {
      "tool.execute.before": async (input, output) => {
        verificar(String(input.tool || ""), output?.args || {});
      },
    };
  },
};

// Legado V1 (nome exportado originalmente no AMBIENTE-BARDO-DEV.MD, Seção 6.3)
export const CB999GuardPlugin = async () => {
  return {
    "tool.execute.before": async (input, output) => {
      verificar(String(input.tool || ""), output?.args || {});
    },
  };
};
