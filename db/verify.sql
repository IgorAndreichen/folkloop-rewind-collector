\set ON_ERROR_STOP on
begin;
do $$
begin
 if has_schema_privilege('anon','rewind_private','USAGE') or has_schema_privilege('authenticated','rewind_private','USAGE') or has_schema_privilege('service_role','rewind_private','USAGE') then raise exception 'Private schema exposed';end if;
 if has_table_privilege('anon','rewind_private.jobs','SELECT') or has_table_privilege('authenticated','rewind_private.jobs','SELECT') or has_table_privilege('service_role','rewind_private.jobs','SELECT') then raise exception 'Direct table access exposed';end if;
 if has_function_privilege('anon','public.rewind_claim(text,text)','EXECUTE') or has_function_privilege('authenticated','public.rewind_claim(text,text)','EXECUTE') then raise exception 'Claim RPC exposed to client';end if;
 if not has_function_privilege('service_role','public.rewind_claim(text,text)','EXECUTE') then raise exception 'Server RPC privilege missing';end if;
end $$;
set local role service_role;
do $$
declare result jsonb;
begin
 result=public.rewind_claim('verifyone',repeat('a',64));if result->>'admitted'<>'true' then raise exception 'First claim failed';end if;
 result=public.rewind_claim('verifyone',repeat('b',64));if result->>'admitted'<>'false' then raise exception 'Duplicate admitted';end if;
 perform public.rewind_update('verifyone','{"done":true,"report":{"profile":{"handle":"verifyone"}}}');
 result=public.rewind_lookup('verifyone');if result->>'done'<>'true' then raise exception 'State read failed';end if;
 result=public.rewind_claim('verifyone',repeat('b',64));if result->>'status'<>'done' then raise exception 'Cache not reused';end if;
 perform public.rewind_claim('verifytwo',repeat('a',64));perform public.rewind_claim('verifythree',repeat('a',64));
 result=public.rewind_claim('verifyfour',repeat('a',64));if result->>'status'<>'rate-limited' then raise exception 'Rate limit failed';end if;
end $$;
rollback;
