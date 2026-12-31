begin;
create table if not exists public.reading_active (
  reader uuid primary key, seen timestamptz not null
);
create index if not exists reading_seen on public.reading_active(seen);
create table if not exists public.reading_daily (
  day date, page text, section text,
  views bigint not null default 0, samples bigint not null default 0,
  primary key(day, page, section)
);
create table if not exists public.reading_total (
  singleton boolean primary key check(singleton), visits bigint not null default 0
);
insert into public.reading_total(singleton) values(true) on conflict do nothing;

alter table public.reading_active enable row level security;
alter table public.reading_daily enable row level security;
alter table public.reading_total enable row level security;
revoke all on public.reading_active, public.reading_daily, public.reading_total
  from public, anon, authenticated;
grant select, insert, update, delete on public.reading_active, public.reading_daily, public.reading_total
  to service_role;

create or replace function public.record_reading(
  p_reader uuid, p_page text, p_section text, p_view boolean
) returns jsonb language plpgsql security invoker set search_path = public as $$
declare
  cutoff timestamptz := now() - interval '90 seconds';
begin
  delete from reading_active where seen < cutoff;
  insert into reading_active values(p_reader, now())
    on conflict(reader) do update set seen = greatest(reading_active.seen, excluded.seen);

  insert into reading_daily(day,page,section,views,samples)
    values((now() at time zone 'Asia/Shanghai')::date,p_page,p_section,p_view::int,(not p_view)::int)
    on conflict(day,page,section) do update set
      views = reading_daily.views + excluded.views,
      samples = reading_daily.samples + excluded.samples;
  if p_view then
    update reading_total set visits = visits + 1 where singleton;
  end if;
  return jsonb_build_object('online',(select count(*) from reading_active where seen >= cutoff),
                            'visits',(select visits from reading_total where singleton));
end;
$$;
revoke execute on function public.record_reading(uuid,text,text,boolean) from public, anon, authenticated;
grant execute on function public.record_reading(uuid,text,text,boolean) to service_role;
commit;
