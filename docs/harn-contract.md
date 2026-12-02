# Contrato esteira ↔ harnaissance — v1

> Documento neutro e versionado. Cada organização guarda uma cópia idêntica e implementa do seu lado. Mudança só por nova versão, aceita pelos dois lados. Não cita ferramental, cliente nem dado de nenhuma organização.

## 1. Papéis

- **Esteira**: o processo de cada organização (gates, artefatos de spec e plano, estado por issue). É a fonte da verdade do estado.
- **harn**: o harnaissance upstream, fixado num commit. Só **executa** cards que a esteira liberou. Nunca escreve no estado da esteira.
- **Adaptador**: o script da organização que fala com a API HTTP do `harn serve` (Python stdlib). Ele envia cards e traz desfechos.

## 2. Estados exigidos para executar

| Lane | Gates fechados antes do harn | Estado mínimo |
|---|---|---|
| completa | intake, spec, plano, crítica | plano aprovado |
| expressa | intake, spec | spec aprovada com plano dispensado registrado |

- O adaptador só cria um card em Ready no harn quando o estado da issue mostra esses gates fechados.
- O **primeiro check** do `harn.toml` é o comando de gate da esteira. Ele lê a issue pelo nome da branch (`harn/<slug>`, com o ID da issue no slug) e falha se o estado não permitir execução. Um card criado ou arrastado à mão para Ready no board do harn falha nesse check e não executa.
- Os gates de execução e de checks só fecham pelo comando de avanço da própria esteira, rodando como `checks`. O harn não fecha gate.

## 3. Travas obrigatórias no `harn.toml`

O adaptador **se recusa a rodar** se faltar qualquer uma:

1. `[agent] extra_args` contém `--strict-mcp-config`. O agente sobe sem nenhum servidor MCP: sem banco, tracker ou GitHub.
2. `[agent] keep_env` contém `CLAUDE_CONFIG_DIR`, apontando para um perfil sem MCP e sem plugin além do carregado por `--plugin-dir`. O harn remove do ambiente do agente todo `CLAUDE_*` fora do `keep_env`.
3. `[autopilot] push = "off"`. O push do harn só age depois de um merge local; com `auto`, um Merge no Review iria ao remoto sem PR.
4. `[autopilot] land = "review"`. Nunca há merge local automático.
5. `[autopilot] queue = false` e `plan = false`. Nada entra em Ready sem passar pela esteira.
6. `[review] enabled = true`.
7. O primeiro item de `checks` é o gate da esteira.

O `sandbox` não conta como trava: no Windows o harn o desliga, e o card avisa.

O `harn.toml` fica fora do versionamento (`.git/info/exclude`). O harn o lê da raiz do projeto, não do worktree.

## 4. Mapeamento de colunas

| Coluna no harn | Na esteira |
|---|---|
| Ready, Running | execução em andamento (sem mudança de gate) |
| Review | checks e reviewer do harn passaram. O adaptador faz push da branch `harn/<slug>` e abre a PR em **draft**. Self-review, PR fora do draft, tracker, merge e entrega seguem no modo conduzido |
| Failed | parada de **bloqueio**, com registro de falha do harness (tentativas, erro). Mesmo desfecho do disjuntor de tentativas da esteira |
| Done | só depois de merge humano, confirmado pela esteira |
| Backlog (devolvido) | tratado como Failed |

## 5. Versão do harn

- Fixar por commit: `cargo install --git <upstream> --rev <sha> harn`, ou build local do mesmo commit.
- O "Update and restart" do harn fica sem uso: ele só age quando o harn roda do próprio checkout.
- Subir de versão só com a suíte de eval de cada organização verde, sem regressão contra o último baseline.
- Mirror privado é opcional, como seguro caso o upstream suma.

## 6. Exposição

`harn serve` escuta em `127.0.0.1`. Acesso de outra máquina só atrás de proxy autenticado (modo proxy do harn com Cloudflare Access ou Tailscale) ou com senha e tokens. Quem alcança a porta dispara agentes que executam shell.

## 7. O que nunca atravessa

Conteúdo de uma organização (IDs de tracker, revisores, configurações de build, dados) não entra na implementação da outra nem no upstream. Uma melhoria genérica no harn (por exemplo `land = "pr"`) pode ir para o upstream como contribuição, sem conteúdo de nenhuma organização.

---
Versão 1 · 2026-12-02
