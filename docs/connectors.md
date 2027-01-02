# Sprites connectors — researched list

Researched **2027-01-02** from inside the `hackmas-configurador`
Sprite with `sprite-env connectors list`. Result: **149
ready-made connectors** available to this Sprite. None of them
needs downloading or installing: Fly dashboard → organization →
**Sprites** → **Connectors** → **Add connector** → pick from the
list → paste the key on the Fly screen or click **Authorize**.
The credential stays in the connector, outside the Sprite; the
gateway injects it at call time.

## Most useful for configuring a project

- **GitHub** (`github`, oauth) — Repos, issues, pull requests
- **Google Gemini** (`gemini`, api_key) — Gemini models via the Google Gemini Developer API
- **Fly** (`fly`, api_key) — Connect S2 Sprites to your organization's Fly private network
- **Supabase Database** (`supabase`, api_key) — Hosted database tables, views and functions over REST
- **Cloudflare** (`cloudflare`, api_key) — Inspect Cloudflare zones and read, create or edit individual DNS records
- **Stripe** (`stripe`, api_key) — Read Stripe payments and billing data and manage your product catalog
- **Sentry** (`sentry`, api_key) — Investigate Sentry issues, events, releases, monitors and replays
- **Resend** (`resend`, api_key) — Send transactional email
- **Vercel** (`vercel`, api_key) — Inspect Vercel deployments, build and runtime logs, checks, domains and analytics
- **Neon** (`neon`, api_key) — Serverless Postgres projects and branches
- **Upstash Redis** (`upstash`, api_key) — Redis data commands over HTTP
- **Pinecone** (`pinecone`, api_key) — Search and manage vectors and documents, generate embeddings, and rerank results
- **Box** (`box`, oauth) — Read, download and upload files in your Box account from trusted Sprites.
- **Deepgram** (`deepgram`, api_key) — Prerecorded speech recognition and text-to-speech
- **Discord** (`discord`, api_key) — Read Discord channels and threads and post messages as your bot
- **Slack (User)** (`slack`, oauth) — Allow Sprites to act on your behalf
- **Notion** (`notion`, api_key) — Read and write Notion pages, databases, data sources, blocks and comments
- **Linear** (`linear`, api_key) — Query and update Linear issues, projects, cycles and teams over GraphQL
- **Meta** (`meta`, api_key) — Muse Spark models via the Meta Model API
- **OpenAI** (`openai`, api_key) — GPT models via the OpenAI API
- **Anthropic** (`anthropic`, api_key) — Claude models via the Anthropic API
- **Mistral AI** (`mistral`, api_key) — Chat, code completion, embeddings, OCR, moderation, audio and batch jobs on Mistral AI models
- **Moonshot AI (Kimi)** (`moonshot_ai`, api_key) — Kimi models through Moonshot AI's OpenAI- and Anthropic-compatible API, plus web search, URL fetch, files and batches
- **Z.ai (GLM)** (`zai`, api_key) — GLM chat completions, web search, page reading, OCR, images, video and transcription on Z.ai's standard API
- **OpenCode Console** (`opencode_console`, api_key) — Pay-as-you-go model inference through OpenCode Console's OpenAI, Anthropic and Gemini-compatible APIs
- **Custom API** (`custom_api`, api_key) — Connect any API with a token
- **Custom MCP** (`custom_mcp`, oauth) — Connect any remote MCP server

Railway and Inngest are **not** in the ready-made list —
connect those via `custom_api` (base URL + token on the Fly
screen). `custom_mcp` does the same for MCP servers.

## All 149, by category

Counts overlap: a connector can sit in more than one category.

### ai-inference (41)

Amazon Bedrock (`bedrock`), Amp (`ampcode`), Anthropic (`anthropic`), Cerebras (`cerebras`), Claude (linked billing) (`claude`), Cloudflare Workers AI (`cloudflare_workers_ai`), Cohere (`cohere`), DeepInfra (`deepinfra`), DigitalOcean Inference (`digitalocean`), Featherless (`featherless`), Fireworks (`fireworks`), FriendliAI (`friendliai`), Google Gemini (`gemini`), Herogpu (`zerogpu`), HeyGen (`heygen`), Hugging Face (`huggingface`), Jina AI (`jina_ai`), Liquid AI (`liquid_ai`), Meshy (`meshy`), Meta (`meta`), MiniMax (`minimax`), Mistral AI (`mistral`), Moonshot AI (Kimi) (`moonshot_ai`), Novita AI (`novita_ai`), Nscale (`nscale`), Ollama (`ollama`), OpenAI (`openai`), OpenCode Console (`opencode_console`), Parasail (`parasail`), Perplexity (`perplexity`), Recraft (`recraft`), Replicate (`replicate`), Sakana API (`sakana`), SiliconFlow (`siliconflow`), StepFun (`stepfun`), SubQ (`subq`), Together AI (`together_ai`), TypeSafeAI (`typesafe`), Venice (`venice`), Writer (`writer`), Z.ai (GLM) (`zai`)

### developer-tools (34)

Aiven (`aiven`), Amp (`ampcode`), Anchor Browser (`anchor_browser`), Bitrise (`bitrise`), Buildkite (`buildkite`), Bunny.net (`bunny`), Chroma Cloud (`chroma_cloud`), Cloudflare (`cloudflare`), CockroachDB Cloud (`cockroachdb_cloud`), Composio Tools (`composio`), Context7 (`context7`), Crowdin (`crowdin`), Depot build insights (`depot`), Fastly (`fastly`), Figma (`figma`), Gcore (`gcore`), Gigapipe (`gigapipe`), GitHub (`github`), GitLab (`gitlab`), Honeycomb (`honeycomb`), Hugging Face (`huggingface`), incident.io (`incident_io`), Mnemom (`mnemom`), n8n (`n8n`), Nango (`nango`), Nebius Serverless AI Jobs (`nebius_jobs`), Pinecone (`pinecone`), Prefect Cloud (`prefect_cloud`), SenseLab (`senselab`), Sentry (`sentry`), Split.io (Harness FME) (`split`), Statsig (`statsig`), Temporal Cloud (`temporal`), Vercel (`vercel`)

### search (24)

Bright Data (`bright_data`), Chroma Cloud (`chroma_cloud`), Clay (`clay`), Cloudflare Web Search (`cloudflare_web_search`), Context7 (`context7`), DataXAPI (`dataxapi`), Exa (`exa`), Firecrawl (`firecrawl`), Geonode (`geonode`), Hyperbrowser (`hyperbrowser`), Jina AI (`jina_ai`), Kagi (`kagi`), Keenable (`keenable`), Linkup (`linkup`), Moonshot AI (Kimi) (`moonshot_ai`), Octen (`octen`), Parallel (`parallel`), Perplexity (`perplexity`), Pinecone (`pinecone`), SerpApi (`serpapi`), Tavily (`tavily`), Tavily MCP (`tavily_mcp`), Usable (`usable`), Z.ai (GLM) (`zai`)

### communication (16)

AgentMail (`agentmail`), Bird (`bird`), Blotato (`blotato`), Discord (`discord`), Discourse (`discourse`), ElevenLabs (`elevenlabs`), GapMCP (`gapmcp`), Nightmail (`nightmail`), Postmark (`postmark`), Pushover (`pushover`), Quo (`quo`), Resend (`resend`), Slack (Bot) (`slack_bot`), Slack (User) (`slack`), Telnyx (`telnyx`), Typefully (`typefully`)

### media (15)

AssemblyAI (`assemblyai`), Cloudflare Workers AI (`cloudflare_workers_ai`), Deepgram (`deepgram`), Descript (`descript`), ElevenLabs (`elevenlabs`), Fish Audio (`fish_audio`), HeyGen (`heygen`), LemonSlice (`lemonslice`), Meshy (`meshy`), Recraft (`recraft`), Replicate (`replicate`), Rev AI (`revai`), Speechify (`speechify`), Spiral (`spiral`), Vocal Bridge (`vocalbridge`)

### web-scraping (15)

Anchor Browser (`anchor_browser`), Apify (`apify`), Bright Data (`bright_data`), Browserbase (`browserbase`), DataXAPI (`dataxapi`), Firecrawl (`firecrawl`), Geonode (`geonode`), Hyperbrowser (`hyperbrowser`), Octen (`octen`), Parallel (`parallel`), Perplexity (`perplexity`), SerpApi (`serpapi`), Steel Browser Tools (`steel`), Tavily (`tavily`), Tavily MCP (`tavily_mcp`)

### storage-databases (9)

Box (`box`), Neon (`neon`), S3-compatible Object Store (`s3_object_store`), Snowflake (`snowflake`), Supabase Database (`supabase`), TigerData (`tigerdata`), Tigris (`tigris`), Upstash Redis (`upstash`), Usable (`usable`)

### productivity (9)

Airtable (`airtable`), Asana (`asana`), Calendly (`calendly`), Figma (`figma`), GapMCP (`gapmcp`), Granola (`granola`), Linear (`linear`), Notion (`notion`), SavvyCal (`savvycal`)

### finance (6)

Era (`era`), Finnhub (`finnhub`), Link (`link`), Massive (`massive`), Square (`square`), Stripe (`stripe`)

### other (3)

Custom API (`custom_api`), Custom MCP (`custom_mcp`), Fly (`fly`)

### social (3)

Ayrshare (`ayrshare`), Postgale (`postgale`), Publora (`publora`)

### ai (2)

Nebius Serverless AI Jobs (`nebius_jobs`), Pinecone (`pinecone`)

### data-enrichment (2)

Clay (`clay`), Spiral (`spiral`)

### crm (1)

Attio (`attio`)

### ai-models (1)

Baseten (`baseten`)

### maps (1)

Radar (`radar`)

### audio (1)

StepFun (`stepfun`)

### weather (1)

Tomorrow.io (`tomorrow_io`)
