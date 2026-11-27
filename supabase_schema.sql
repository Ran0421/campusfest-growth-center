-- Run once in the Supabase SQL editor (only needed if you set SUPABASE_URL / SUPABASE_KEY)
create table if not exists plan     (campaign_id text primary key, budget double precision, elasticity double precision, show_boost double precision, updated_at text);
create table if not exists settings (key text primary key, value text);
create table if not exists tasks    (id bigint generated always as identity primary key, title text, description text, campaign_id text, idea text, owner text,
                                     due_date text, status text, priority text, source text, created_at text, updated_at text);
create table if not exists log      (id bigint generated always as identity primary key, ts text, actor text, action text, detail text);
-- For a quick demo, disable RLS or add permissive policies:
alter table plan disable row level security; alter table settings disable row level security;
alter table tasks disable row level security; alter table log disable row level security;
