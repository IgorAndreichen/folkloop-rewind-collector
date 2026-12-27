-- Apply on a fresh database with automatic Data API grants disabled.
-- This schema is deliberately absent from Data API exposed schemas.
create schema if not exists rewind_private;
revoke all on schema rewind_private from public, anon, authenticated, service_role;
create table rewind_private.jobs (
  handle text primary key check (handle ~ '^[a-z0-9_]{1,15}$'),
  client_hash text not null check (client_hash ~ '^[a-f0-9]{64}$'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  status text not null check (status in ('running','done','failed')),
  state jsonb not null default '{}'::jsonb,
  reserved_usd numeric(8,4) not null default 0.1150
);
alter table rewind_private.jobs enable row level security;
revoke all on rewind_private.jobs from public, anon, authenticated, service_role;
create table rewind_private.budget (id integer primary key check (id=1), admitted integer not null default 0, reserved_usd numeric(10,4) not null default 0);
insert into rewind_private.budget(id) values(1);
alter table rewind_private.budget enable row level security;
revoke all on rewind_private.budget from public,anon,authenticated,service_role;
create index rewind_client_created on rewind_private.jobs(client_hash,created_at);

create or replace function public.rewind_claim(p_handle text,p_client text) returns jsonb
language plpgsql security definer set search_path=pg_catalog as $$
declare existing rewind_private.jobs; count_total integer; count_client integer;
begin
  if p_handle !~ '^[a-z0-9_]{1,15}$' or p_client !~ '^[a-f0-9]{64}$' then raise exception 'Invalid input';end if;
  perform pg_advisory_xact_lock(2026,8794);
  select * into existing from rewind_private.jobs where handle=p_handle;
  if found then
    if existing.status='running' and existing.updated_at<now()-interval '5 minutes' then
      update rewind_private.jobs set status='failed',updated_at=now(),state=state || jsonb_build_object('error','Collection did not finish. No automatic paid retry was started.') where handle=p_handle returning * into existing;
    end if;
    return jsonb_build_object('admitted',false,'status',existing.status,'state',existing.state);
  end if;
  select admitted into count_total from rewind_private.budget where id=1;
  if count_total>=500 then return jsonb_build_object('admitted',false,'status','capacity');end if;
  select count(*) into count_client from rewind_private.jobs where client_hash=p_client and created_at>now()-interval '1 hour';
  if count_client>=3 then return jsonb_build_object('admitted',false,'status','rate-limited');end if;
  insert into rewind_private.jobs(handle,client_hash,status) values(p_handle,p_client,'running');
  update rewind_private.budget set admitted=admitted+1,reserved_usd=reserved_usd+0.1150 where id=1;
  return jsonb_build_object('admitted',true,'status','running');
end $$;

create or replace function public.rewind_update(p_handle text,p_state jsonb) returns jsonb
language plpgsql security definer set search_path=pg_catalog as $$
begin
  update rewind_private.jobs set state=p_state,updated_at=now(),status=case when p_state ? 'error' then 'failed' when p_state->>'done'='true' then 'done' else 'running' end where handle=p_handle;
  return '{}'::jsonb;
end $$;

create or replace function public.rewind_lookup(p_handle text) returns jsonb
language sql security definer set search_path=pg_catalog as $$
  select state from rewind_private.jobs where handle=p_handle;
$$;

revoke all on function public.rewind_claim(text,text) from public,anon,authenticated;
revoke all on function public.rewind_update(text,jsonb) from public,anon,authenticated;
revoke all on function public.rewind_lookup(text) from public,anon,authenticated;
grant usage on schema public to service_role;
grant execute on function public.rewind_claim(text,text) to service_role;
grant execute on function public.rewind_update(text,jsonb) to service_role;
grant execute on function public.rewind_lookup(text) to service_role;
-- No direct table or schema grants. No sequence is used.
-- Keep public exposed for the three RPCs only; do not expose rewind_private.
