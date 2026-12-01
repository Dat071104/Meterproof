{% macro source_manifest_json_literal() -%}
'{{ tojson(var("source_manifest")) | replace("'", "''") }}'::jsonb
{%- endmacro %}
