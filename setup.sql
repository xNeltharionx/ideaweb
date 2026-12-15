-- Idea Web: run this once in Supabase → SQL Editor → New query → Run.

create table if not exists public.ideas (
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  id text not null,
  data jsonb not null default '{}'::jsonb,
  deleted boolean not null default false,
  updated_at timestamptz not null default now(),
  primary key (user_id, id)
);

create table if not exists public.cats (
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  id text not null,
  data jsonb not null default '{}'::jsonb,
  deleted boolean not null default false,
  updated_at timestamptz not null default now(),
  primary key (user_id, id)
);

create index if not exists ideas_user_updated on public.ideas (user_id, updated_at);
create index if not exists cats_user_updated on public.cats (user_id, updated_at);

-- The server stamps every change, so devices with wrong clocks still sync.
create or replace function public.iw_touch() returns trigger language plpgsql as $$
begin new.updated_at := now(); return new; end $$;
drop trigger if exists ideas_touch on public.ideas;
create trigger ideas_touch before insert or update on public.ideas for each row execute function public.iw_touch();
drop trigger if exists cats_touch on public.cats;
create trigger cats_touch before insert or update on public.cats for each row execute function public.iw_touch();

-- Only you can see or change your rows.
alter table public.ideas enable row level security;
alter table public.cats enable row level security;
drop policy if exists "own ideas" on public.ideas;
create policy "own ideas" on public.ideas for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);
drop policy if exists "own cats" on public.cats;
create policy "own cats" on public.cats for all to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- Live updates between your devices.
do $$ begin
  begin alter publication supabase_realtime add table public.ideas; exception when duplicate_object then null; end;
  begin alter publication supabase_realtime add table public.cats; exception when duplicate_object then null; end;
end $$;

-- Private storage for images, videos and files (each user gets their own folder).
insert into storage.buckets (id, name, public) values ('media', 'media', false) on conflict (id) do nothing;
drop policy if exists "own media read" on storage.objects;
create policy "own media read" on storage.objects for select to authenticated using (bucket_id = 'media' and (storage.foldername(name))[1] = auth.uid()::text);
drop policy if exists "own media write" on storage.objects;
create policy "own media write" on storage.objects for insert to authenticated with check (bucket_id = 'media' and (storage.foldername(name))[1] = auth.uid()::text);
drop policy if exists "own media update" on storage.objects;
create policy "own media update" on storage.objects for update to authenticated using (bucket_id = 'media' and (storage.foldername(name))[1] = auth.uid()::text);
drop policy if exists "own media delete" on storage.objects;
create policy "own media delete" on storage.objects for delete to authenticated using (bucket_id = 'media' and (storage.foldername(name))[1] = auth.uid()::text);
