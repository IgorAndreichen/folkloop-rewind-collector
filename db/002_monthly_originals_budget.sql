-- Upgrade only future reservations; existing reports and admitted totals stay unchanged.
alter table rewind_private.jobs alter column reserved_usd set default 0.1600;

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
  update rewind_private.budget set admitted=admitted+1,reserved_usd=reserved_usd+0.1600 where id=1;
  return jsonb_build_object('admitted',true,'status','running');
end $$;


revoke all on function public.rewind_claim(text,text) from public,anon,authenticated;
grant execute on function public.rewind_claim(text,text) to service_role;
-- Existing RLS, table privileges and exposed schemas are unchanged. No sequence is used.
