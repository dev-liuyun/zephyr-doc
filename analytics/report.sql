-- 近 30 天，按北京时间统计。page 包含版本号。
select page, sum(views) as views, sum(samples) as reading_samples
from public.reading_daily
where day >= (now() at time zone 'Asia/Shanghai')::date - 29
group by page order by views desc limit 50;

select page, section, sum(samples) as reading_samples
from public.reading_daily
where day >= (now() at time zone 'Asia/Shanghai')::date - 29 and section <> ''
group by page, section order by reading_samples desc limit 50;
