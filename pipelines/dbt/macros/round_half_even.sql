{% macro round_half_even(expression, scale=2) -%}
{% set factor = "power(10::numeric, " ~ scale ~ ")" %}
{% set scaled = "(abs(" ~ expression ~ ") * " ~ factor ~ ")" %}
(
  case
    when {{ expression }} is null then null::numeric
    else sign({{ expression }}) * (
      trunc({{ scaled }})
      + case
          when ({{ scaled }} - trunc({{ scaled }})) < 0.5 then 0
          when ({{ scaled }} - trunc({{ scaled }})) > 0.5 then 1
          when mod(trunc({{ scaled }}), 2) = 0 then 0
          else 1
        end
    ) / {{ factor }}
  end
)
{%- endmacro %}
