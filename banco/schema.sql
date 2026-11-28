-- =============================================================================
-- OdontoMind — esquema do banco no Supabase
-- Rode no SQL Editor do projeto. Pode ser executado mais de uma vez (idempotente).
-- Todas as tabelas usam o prefixo om_ para conviver com outras tabelas do projeto.
-- =============================================================================

create extension if not exists vector with schema extensions;

-- Perfil de cada usuário (criado automaticamente no cadastro)
create table if not exists public.om_profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  nome text,
  is_admin boolean not null default false,
  criado_em timestamptz not null default now()
);

-- Conversas e mensagens (histórico por usuário)
create table if not exists public.om_conversations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  titulo text not null default 'Nova conversa',
  criado_em timestamptz not null default now(),
  atualizado_em timestamptz not null default now()
);
create index if not exists om_conversations_user_idx on public.om_conversations (user_id, atualizado_em desc);

create table if not exists public.om_messages (
  id bigint generated always as identity primary key,
  conversation_id uuid not null references public.om_conversations (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null,
  sources jsonb,
  meta jsonb,
  criado_em timestamptz not null default now()
);
create index if not exists om_messages_conv_idx on public.om_messages (conversation_id, id);

-- Acervo: trechos de livros, manuais, Biblioteca de Referência e artigos salvos, com embeddings
create table if not exists public.om_chunks (
  id text primary key,
  content text not null,
  embedding extensions.vector(384) not null,
  metadata jsonb not null default '{}'::jsonb,
  criado_em timestamptz not null default now()
);
create index if not exists om_chunks_source_idx on public.om_chunks ((metadata ->> 'source'));
create index if not exists om_chunks_collection_idx on public.om_chunks ((metadata ->> 'collection'));

-- Artigos que o administrador salvou pela "Biblioteca de artigos"
create table if not exists public.om_saved_articles (
  id text primary key,
  dados jsonb not null,
  chunks_count integer not null default 0,
  criado_em timestamptz not null default now()
);

-- Contador diário de uso da chave padrão do sistema
create table if not exists public.om_usage (
  dia date primary key,
  requisicoes integer not null default 0
);

create or replace function public.om_increment_usage()
returns integer
language sql
security definer
set search_path = ''
as $$
  insert into public.om_usage (dia, requisicoes)
  values ((now() at time zone 'America/Sao_Paulo')::date, 1)
  on conflict (dia) do update set requisicoes = public.om_usage.requisicoes + 1
  returning requisicoes;
$$;

-- Cria o perfil quando alguém se cadastra
create or replace function public.om_handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.om_profiles (id, nome)
  values (new.id, coalesce(new.raw_user_meta_data ->> 'nome', split_part(new.email, '@', 1)))
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists om_on_auth_user_created on auth.users;
create trigger om_on_auth_user_created
  after insert on auth.users
  for each row execute function public.om_handle_new_user();

-- Sessões de login persistentes ("manter conectado" ao recarregar a página).
-- O navegador guarda um código aleatório; aqui fica só o hash SHA-256 dele.
create table if not exists public.om_sessions (
  token_hash text primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  expira_em timestamptz not null,
  criado_em timestamptz not null default now()
);
create index if not exists om_sessions_user_idx on public.om_sessions (user_id);

-- =============================================================================
-- Segurança (Row Level Security)
-- O app acessa o banco pelo servidor com a chave secreta. As políticas abaixo
-- garantem que, mesmo pela API pública, cada pessoa só veja os próprios dados.
-- Acervo, artigos salvos e cota não têm política pública: só o servidor acessa.
-- =============================================================================
alter table public.om_profiles enable row level security;
alter table public.om_conversations enable row level security;
alter table public.om_messages enable row level security;
alter table public.om_chunks enable row level security;
alter table public.om_saved_articles enable row level security;
alter table public.om_usage enable row level security;
alter table public.om_sessions enable row level security;

drop policy if exists "perfil: dono lê" on public.om_profiles;
create policy "perfil: dono lê" on public.om_profiles
  for select to authenticated using ((select auth.uid()) = id);

drop policy if exists "conversas: dono gerencia" on public.om_conversations;
create policy "conversas: dono gerencia" on public.om_conversations
  for all to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);

drop policy if exists "mensagens: dono gerencia" on public.om_messages;
create policy "mensagens: dono gerencia" on public.om_messages
  for all to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);

revoke all on function public.om_increment_usage() from public, anon, authenticated;
revoke all on function public.om_handle_new_user() from public, anon, authenticated;
