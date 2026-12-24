with rounded as (
    select
        {{ round_half_even('1.245::numeric') }} as half_even_down,
        {{ round_half_even('1.255::numeric') }} as half_even_up,
        {{ round_half_even('2.245::numeric') }} as even_tie_down,
        {{ round_half_even('-1.245::numeric') }} as negative_even_tie,
        {{ round_half_even('-1.255::numeric') }} as negative_odd_tie
)
select *
from rounded
where half_even_down <> 1.24::numeric
   or half_even_up <> 1.26::numeric
   or even_tie_down <> 2.24::numeric
   or negative_even_tie <> -1.24::numeric
   or negative_odd_tie <> -1.26::numeric
