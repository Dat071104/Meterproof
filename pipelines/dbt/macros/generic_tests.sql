{% test unique_combination_of_columns(model, combination_of_columns) %}
select
  {% for column in combination_of_columns %}
    {{ column }}{% if not loop.last %}, {% endif %}
  {% endfor %}
from {{ model }}
group by
  {% for column in combination_of_columns %}
    {{ column }}{% if not loop.last %}, {% endif %}
  {% endfor %}
having count(*) > 1
{% endtest %}

{% test relationships_same_tenant(
    model,
    to,
    column_name,
    to_column_name,
    additional_column_name=none,
    to_additional_column_name=none
) %}
select child.tenant_id, child.{{ column_name }}
from {{ model }} as child
where child.{{ column_name }} is not null
  and not exists (
    select 1
    from {{ to }} as parent
    where parent.tenant_id = child.tenant_id
      and parent.{{ to_column_name }} = child.{{ column_name }}
      {% if additional_column_name and to_additional_column_name %}
      and parent.{{ to_additional_column_name }} = child.{{ additional_column_name }}
      {% endif %}
  )
{% endtest %}

{% test money(model, column_name, allow_negative=false) %}
select {{ column_name }}
from {{ model }}
where {{ column_name }} is not null
  and (
    {% if not allow_negative %}
    {{ column_name }} < 0
    or
    {% endif %}
    abs({{ column_name }}) >= 1000000000000
    or {{ column_name }}::text !~ '{% if allow_negative %}^-?{% endif %}(0|[1-9][0-9]{0,11})(\.[0-9]{1,12})?$'
  )
{% endtest %}
