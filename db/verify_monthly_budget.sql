\set ON_ERROR_STOP on
begin;
-- Run after 001, seed an old saved report, then apply 002. No automatic grants are needed.
do $$
declare result jsonb; before_count integer; before_budget numeric;
begin
 select admitted,reserved_usd into before_count,before_budget from rewind_private.budget where id=1;
 result=public.rewind_claim('oldcached',repeat('a',64));
 if result->>'status'<>'done' or result->>'admitted'<>'false' then raise exception 'Old cache was invalidated';end if;
 if (select admitted from rewind_private.budget where id=1)<>before_count then raise exception 'Cached lookup charged';end if;
 result=public.rewind_claim('newmonthly',repeat('b',64));
 if result->>'admitted'<>'true' then raise exception 'New admission failed';end if;
 if (select reserved_usd from rewind_private.jobs where handle='oldcached')<>0.1150 then raise exception 'Old reservation modified';end if;
 if (select reserved_usd from rewind_private.jobs where handle='newmonthly')<>0.1600 then raise exception 'New reservation incorrect';end if;
 if (select reserved_usd from rewind_private.budget where id=1)<>before_budget+0.1600 then raise exception 'Ledger increment incorrect';end if;
 if (select state#>>'{report,top,0,views}' from rewind_private.jobs where handle='oldcached')<>'6422' then raise exception 'Old report changed';end if;
end $$;
rollback;
