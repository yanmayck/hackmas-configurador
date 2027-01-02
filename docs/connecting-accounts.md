# Connecting your accounts — explained like you're three

*(Resumo em português no fim desta página.)*

## The whole idea in one picture

Imagine the agent is a **new employee**. He lives in a small rented
room at Fly.io. That room is called a **Sprite** — it is just a
small Linux computer that Fly.io rents to you.

To work on your accounts (GitHub, Stripe, and so on), the employee
needs permission. He **never** gets your password. The keys are
kept by a **doorman** at Fly.io. That doorman is called a
**connector**.

It works like this, every time:

1. The employee asks the doorman: "call GitHub for me."
2. The doorman uses the key he is holding and makes the call.
3. The doorman gives back only the answer.

The employee never sees the key. So if somebody tricks the
employee, there is no key in the room to steal. That is the whole
point of this project.

**You** are the one who gives each key to the doorman, **once**,
on Fly.io's own website. The agent never creates an account in
your name and never logs in with your password. After you hand
over a key once, the agent can ask the doorman to use it, and a
set of rules in code (the **policy** — think of it as the
employee's rulebook) decides what he is allowed to ask for.

**Golden rule:** a key is typed **only** on Fly.io's website, in
the screen described below. Never in chat. Never in code. Never
in GitHub. Nowhere else.

## Words you will see, translated

- **Sprite** — the small rented room (a small Linux computer) at
  Fly.io where the agent lives.
- **Connector** — the doorman. He holds one key (for GitHub, for
  Gemini, …) outside the room and makes calls with it.
- **API key** — a long secret password that a service gives you so
  a program can act on your account. It is a key. Treat it like a
  house key: hand it to the doorman, don't write it on the wall.
- **Authorize / consent screen** — some services don't give you a
  key to copy. Instead they show you a screen that says "this app
  wants permission, yes or no?" and you click the **Authorize**
  button. That screen is sometimes called an "OAuth consent
  screen". It just means: you clicked yes, on that service's own
  website, so no key ever passes through your hands.
- **Env var** (environment variable) — a named note the program
  reads when it starts, like `DATABASE_URL`. The *name* is public
  and safe to share. The *value* is the secret, and it only ever
  travels through the doorman.
- **Deploy** — putting the project online so other people can open
  it in a browser.
- **Health check** — opening the project's `/health` page to ask
  "are you alive?" If it answers `{"status": "ok"}`, it is alive.

## Where you click, step by step (same for every account)

1. Open your browser and go to **fly.io**. Log in with your Fly.io
   account. You should see your dashboard.
2. Open your **organization**. An organization is just your
   account's workspace at Fly.io — for this project it is called
   `yan-mayck`. If you have only one, you may already be inside it.
3. Click **Sprites**. You will see the list of rooms. Ours is
   called `hackmas-configurador`.
4. Click **Connectors**. You will see the doormen you already have
   (GitHub is probably there) and a button to add more.
5. Click **Add connector**. A list of services appears: GitHub,
   Google Gemini, Fly.io, Supabase, and many others.
6. Click the service you want to connect.
7. One of two screens appears:
   - a screen with a box asking you to **paste a key** — paste it
     there, on that Fly.io screen, and click the connect button; or
   - a screen that sends you to that service's own website to click
     **Authorize** — click it, and you come back to Fly.io.
8. Done. That service now shows in the Connectors list as
   connected. The agent can now ask the doorman to call it.

That's it. You do this once per account. You never type a key
anywhere else.

### About those long links

You will see links like this one:

```
https://fly.io/dashboard/yan-mayck/sprites/connectors/new?type=gemini&sprite=hackmas-configurador
```

Don't panic, read it in pieces:

- `fly.io/dashboard/yan-mayck` — your workspace at Fly.io.
- `sprites/connectors/new` — the "add a doorman" screen from
  step 5 above.
- `type=gemini` — this little piece only means "open the screen
  with **Google Gemini already chosen** in the list". Nothing
  more. If you open the screen without it and click Gemini in the
  list yourself, you land in exactly the same place.
- `sprite=hackmas-configurador` — this piece means "this doorman
  works for the room called hackmas-configurador".

So `type=github` means "GitHub already chosen", `type=fly` means
"Fly.io already chosen", `type=supabase` means "Supabase already
chosen", and so on. It is a shortcut, not magic.

## GitHub — no key to copy, just click Authorize

What you do:

1. Go to Fly.io → your organization → **Sprites** →
   **Connectors** → **Add connector**.
2. Click **GitHub** in the list.
3. Fly.io sends you to GitHub's own website. If GitHub asks, log
   in with your GitHub account.
4. GitHub shows a screen saying, in plain words, "this app wants
   permission to use your GitHub account" with an **Authorize**
   button. That screen is the famous "consent screen". There is
   **no key to copy** — clicking Authorize *is* the whole thing.
5. Click **Authorize**. GitHub sends you back to Fly.io, and
   GitHub now appears as connected.

What happens after: the agent can ask the doorman to read your
GitHub (who you are, your list of projects) and it really works
today. The agent never sees a GitHub password or key.

If you skip this: the agent cannot touch your GitHub at all.

## Google Gemini — the brain, this one is required

Gemini is the AI that thinks for this agent. No Gemini, no agent:
it stops and tells you to connect it, instead of pretending.

What you do:

1. Open <https://aistudio.google.com/apikey> and log in with your
   Google account.
2. Click the button to create an API key. Google shows you a long
   secret text. That is the key. Copy it.
3. Now go to Fly.io → your organization → **Sprites** →
   **Connectors** → **Add connector** → click **Google Gemini**.
   (Or open the long link above — remember, `type=gemini` only
   means Gemini is already chosen for you.)
4. A screen appears with a box. Paste the key **in that box, on
   that Fly.io screen**. Click the connect button.
5. Google Gemini now appears as connected. Done.

What happens after: when the agent needs to think, he asks the
doorman, the doorman calls Gemini with the key, and only Gemini's
answer comes back into the room. The key never enters the room.

If you skip this: the agent refuses to run and prints these same
instructions. That refusal is on purpose.

## Fly.io itself — one click

You already have the Fly.io account and the room, so this one is
easy: Fly.io → your organization → **Sprites** → **Connectors** →
**Add connector** → click **Fly.io** → confirm. No key to copy;
you are already logged in, so Fly.io just asks "yes?" and you say
yes.

With it, the agent can ask Fly.io to create separate machines for
your project. Without it, the deploy that already works today —
the project running as a supervised service inside the Sprite,
with a public address — still works; creating separate machines
is reported as planned, not faked.

## Supabase — paste two things on the Fly.io screen

Supabase is a hosted database (a place that stores your project's
data). What you do:

1. Log in at supabase.com and open your project.
2. In the project menu, open **Settings**, then **API Keys**.
3. Copy two things from that page: the **Project URL** (the
   address of your database) and the **secret key** (the long
   secret text).
4. Go to Fly.io → **Sprites** → **Connectors** → **Add
   connector** → click **Supabase**.
5. Paste both things into the boxes on that Fly.io screen and
   connect.

One warning, in plain words: that secret key is powerful. It can
read and change everything in your database, skipping the normal
per-user locks. That is exactly why it goes to the doorman and
never into code or chat. Also, this connection reaches the
database only — it does not create new Supabase projects for you.

## Railway, Stripe, Inngest, Sentry, Resend, Cloudflare

Same dance for all of them:

1. Log in on that service's own website.
2. Find its "API keys" page (below) and create/copy the key there.
3. Go to Fly.io → **Sprites** → **Connectors** → **Add
   connector**, choose the custom/API option, and paste the key
   into the box on that Fly.io screen. (In the long link this
   shows up as `type=custom_api`, which only means "a service
   where you paste a key yourself".)

Where the key lives in each service:

- **Railway** (hosting — puts your app online): Account Settings
  → Tokens. Create a token there, copy it, paste it on Fly.io.
- **Stripe** (payments): Developers → API keys. Use the **test**
  secret key first — test mode moves no real money. Real-money
  keys and identity checks are yours, never the agent's.
- **Inngest** (background jobs/events, so you don't run your own
  Redis): your app's Manage page shows an event key and a signing
  key. Copy them, paste them on Fly.io.
- **Sentry** (error tracking — tells you when your app crashes):
  Settings → Auth Tokens for the token; your project's Settings →
  Client Keys shows the DSN (the address errors are sent to).
- **Resend** (sending email): the API Keys page. Proving you own
  your domain needs DNS records (address-book entries for your
  domain) that only you can add.
- **Cloudflare** (domain/DNS — the address book that points your
  domain at your app): My Profile → API Tokens. Create a token
  limited to editing DNS for your domain only, not a master key.
  Buying a domain is always your job, never the agent's.

If you skip one of these: the agent can still plan what that
service would need (which settings, which env var *names*), but it
cannot configure your account there. Those steps are reported as
`planned_not_executed` — which simply means "planned, not done,
because this account is not connected yet". It names the account
that would unlock them. Nothing is faked.

## How the agent "logs in" while working (he doesn't)

The agent never logs in anywhere. When he needs GitHub, he asks
the doorman; the doorman puts the key on the call and brings back
the answer. The code contains no password and no key. If the code
leaks, no account of yours leaks with it.

## After connecting: how to run it and see it work

1. Open the terminal of the Sprite (the room). If you use
   Antigravity Remote or the Fly.io dashboard console, that is the
   same room.
2. Type these two commands, one at a time, pressing Enter after
   each:

   ```bash
   cd /home/sprite/hackmas-configurador
   python3 demo.py --approved
   ```

   The first command walks into the project's folder. The second
   starts the demo; `--approved` means "the human already said
   yes to the plan".
3. What you should see on screen: Gemini reads the handoff note
   (the **manifest** — a structured note saying what the project
   needs), the rulebook blocks anything forbidden, the broken
   example project gets fixed, put online, and tested.
4. Open <https://hackmas-configurador-bht6o.sprites.app/health>
   in your browser. If you see `{"status": "ok", ...}`, the
   project is alive online. That page is the health check.

If Gemini is not connected yet, step 2 stops early and prints the
Gemini instructions above. That is the agent being honest, not
broken.

## What if I don't use Fly.io?

Then the doorman changes, not the idea. Running the agent on your
own computer or server, the keys would live in that machine's env
vars — which works, but puts the keys in the same room as the
agent, exactly the risk this project avoids. For Hack-mas it has
to be a Sprite anyway; that is the event's rule. After the event,
where the employee lives is your choice.

## A service that is not in the list?

See [plugins.md](plugins.md): the agent reads that service's
official documentation and proposes a plugin *draft* (a written
description, never code that runs itself). A draft never runs.
You approve it, tests pass, and only then can it be used — and the
rulebook still checks every action. If there is no official
documentation, the agent writes down the gap and files an update
task instead of inventing how the service works.

---

## Resumo em português, bem simples

O agente é um funcionário. Ele mora numa salinha alugada na
Fly.io, chamada **Sprite**. Quem guarda as chaves das tuas contas
é um porteiro, chamado **connector**, que fica fora da salinha.
O funcionário pede, o porteiro chama o serviço com a chave e
devolve só a resposta. O funcionário nunca vê senha nem chave.

Tu entrega cada chave pro porteiro **uma vez só**, no site da
Fly.io: entra em fly.io logado → tua organização (teu espaço na
Fly, aqui é `yan-mayck`) → **Sprites** → **Connectors** → **Add
connector** → clica no serviço → cola a chave na caixinha daquela
tela, ou aperta **Authorize** se o serviço pedir. Nunca cola chave
em chat, código ou GitHub.

- **GitHub:** não tem chave pra copiar. Clica, abre a tela do
  GitHub, aperta **Authorize**, voltou conectado. É só isso que
  "consentimento/OAuth" quer dizer.
- **Gemini (o cérebro, obrigatório):** cria a chave grátis em
  aistudio.google.com/apikey com tua conta Google, copia, e cola
  na tela da Fly. Naquele link comprido, `type=gemini` só quer
  dizer "já abre com o Gemini escolhido na lista" e
  `sprite=hackmas-configurador` quer dizer "pra esta salinha". Sem
  o link, é escolher na lista, dá no mesmo.
- **Stripe, Railway, Supabase e os outros:** cada serviço tem uma
  página de chaves dentro da conta dele. Copia de lá, cola na tela
  da Fly. Mesmo desenho sempre.
- Sem conectar uma conta, o agente planeja mas não configura
  aquela conta, e diz isso na tela (`planned_not_executed` =
  "planejado, não feito, falta conectar").
- Pra rodar depois de conectar: terminal do Sprite,
  `cd /home/sprite/hackmas-configurador`, depois
  `python3 demo.py --approved`, e confere
  https://hackmas-configurador-bht6o.sprites.app/health
  respondendo `{"status": "ok"}`.
- Sem Fly.io, muda o porteiro, não a ideia: as chaves iriam nas
  variáveis de ambiente da tua máquina, com o risco que esse
  projeto evita. No Hack-mas é Sprite por regra do evento.
