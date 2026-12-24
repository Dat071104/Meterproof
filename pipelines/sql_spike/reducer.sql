-- Load this file and call meterproof_reduce_fixture(<fixture>::jsonb).
-- Set the second argument to true for M1 (bill each successful attempt).
-- The function returns only candidate facts; comparison and verdicts belong to the caller.
-- psql stdin call: SELECT case_id, origin, facts FROM meterproof_reduce_fixture(:'fixture_json'::jsonb, false) ORDER BY case_id;

CREATE OR REPLACE FUNCTION meterproof_round_half_even(p_value numeric, p_scale integer)
RETURNS numeric
LANGUAGE plpgsql
IMMUTABLE
STRICT
AS $function$
DECLARE
    v_factor numeric;
    v_magnitude numeric;
    v_integer numeric;
    v_fraction numeric;
BEGIN
    IF p_scale < 0 OR p_scale > 12 THEN
        RAISE EXCEPTION 'scale must be between 0 and 12, got %', p_scale;
    END IF;

    v_factor := power(10::numeric, p_scale);
    v_magnitude := abs(p_value) * v_factor;
    v_integer := trunc(v_magnitude);
    v_fraction := v_magnitude - v_integer;

    IF v_fraction > 0.5 OR (v_fraction = 0.5 AND mod(v_integer, 2) = 1) THEN
        v_integer := v_integer + 1;
    END IF;

    IF p_value < 0 THEN
        RETURN -v_integer / v_factor;
    END IF;
    RETURN v_integer / v_factor;
    END;
$function$;

CREATE OR REPLACE FUNCTION meterproof_p1_reduce_case(
    p_case_id text,
    p_origin text,
    p_billing_period_id text,
    p_period_start timestamptz,
    p_period_end timestamptz,
    p_as_known_at timestamptz,
    p_as_known_at_text text,
    p_unit_price_usd text,
    p_receipts jsonb,
    p_invoice_exclusion text,
    p_provider_spend_in_scope boolean,
    p_invoice_in_scope boolean,
    p_bill_per_attempt boolean
)
RETURNS TABLE(case_id text, origin text, facts jsonb)
LANGUAGE plpgsql
AS $function$
DECLARE
    v_receipt jsonb;
    v_money text;
    v_billable_units integer;
    v_customer_charge numeric(24,2);
    v_known_provider_spend numeric(24,12);
    v_unattributed_known_spend numeric(24,12);
    v_invoice_amount numeric(24,12);
    v_invoice_delta numeric(24,12);
    v_provider_generation_ids jsonb;
    v_counted_invoice_event_ids jsonb;
    v_unresolved_items jsonb;
    v_late_exclusions jsonb;
    v_source_exclusions jsonb;
    v_facts jsonb;
BEGIN
    IF p_receipts IS NULL OR jsonb_typeof(p_receipts) <> 'array' THEN
        RAISE EXCEPTION 'receipts must be a JSON array for case %', p_case_id;
    END IF;
    IF p_period_start >= p_period_end THEN
        RAISE EXCEPTION 'billing period must have start before end';
    END IF;
    IF p_unit_price_usd IS NULL OR p_unit_price_usd !~ '^(0|[1-9][0-9]{0,11})([.][0-9]{1,12})?$' THEN
        RAISE EXCEPTION 'unit_price_usd is outside the D5 decimal representation: %', p_unit_price_usd;
    END IF;

    FOR v_receipt IN SELECT value FROM jsonb_array_elements(p_receipts)
    LOOP
        IF v_receipt->>'source_event_id' IS NULL THEN
            RAISE EXCEPTION 'source_event_id is required in case %', p_case_id;
        END IF;

        v_money := v_receipt->>'known_provider_cost_usd';
        IF v_money IS NOT NULL AND v_money !~ '^(0|[1-9][0-9]{0,11})([.][0-9]{1,12})?$' THEN
            RAISE EXCEPTION 'known_provider_cost_usd is outside the D5 decimal representation: %', v_money;
        END IF;
        v_money := v_receipt->>'invoice_amount_usd';
        IF v_money IS NOT NULL AND v_money !~ '^(0|[1-9][0-9]{0,11})([.][0-9]{1,12})?$' THEN
            RAISE EXCEPTION 'invoice_amount_usd is outside the D5 decimal representation: %', v_money;
        END IF;
        IF v_receipt->>'source_kind' = 'PROVIDER'
           AND v_receipt->>'outcome' = 'PROVIDER_CONFIRMED_BILLED'
           AND (v_receipt->>'known_provider_cost_usd' IS NULL OR v_receipt->>'provider_generation_id' IS NULL) THEN
            RAISE EXCEPTION 'billed provider receipts require cost and provider_generation_id';
        END IF;
        IF v_receipt->>'source_kind' = 'INVOICE'
           AND v_receipt->>'outcome' = 'INVOICE_OBSERVED'
           AND v_receipt->>'invoice_amount_usd' IS NULL THEN
            RAISE EXCEPTION 'invoice receipts require invoice_amount_usd';
        END IF;
    END LOOP;

    WITH expanded AS (
        SELECT value AS receipt
        FROM jsonb_array_elements(p_receipts)
    ),
    deduplicated AS (
        SELECT DISTINCT ON ((receipt->>'source_event_id') COLLATE "C") receipt
        FROM expanded
        ORDER BY (receipt->>'source_event_id') COLLATE "C",
                 (receipt->>'first_observed_at')::timestamptz,
                 (receipt->>'source_receipt_id') COLLATE "C"
    ),
    period_rows AS (
        SELECT receipt
        FROM deduplicated
        WHERE (receipt->>'occurred_at')::timestamptz >= p_period_start
          AND (receipt->>'occurred_at')::timestamptz < p_period_end
          AND (receipt->>'billing_period_id' IS NULL
               OR receipt->>'billing_period_id' = p_billing_period_id)
    ),
    eligible AS (
        SELECT receipt
        FROM period_rows
        WHERE (receipt->>'first_observed_at')::timestamptz <= p_as_known_at
    ),
    provider_generations AS (
        SELECT DISTINCT ON ((receipt->>'provider_generation_id') COLLATE "C") receipt
        FROM eligible
        WHERE receipt->>'source_kind' = 'PROVIDER'
          AND receipt->>'outcome' = 'PROVIDER_CONFIRMED_BILLED'
          AND receipt->>'provider_generation_id' IS NOT NULL
        ORDER BY (receipt->>'provider_generation_id') COLLATE "C",
                 (receipt->>'first_observed_at')::timestamptz,
                 (receipt->>'source_event_id') COLLATE "C"
    ),
    invoice_rows AS (
        SELECT receipt->>'source_event_id' AS source_event_id,
               (receipt->>'invoice_amount_usd')::numeric(24,12) AS amount
        FROM eligible
        WHERE receipt->>'source_kind' = 'INVOICE'
          AND receipt->>'outcome' = 'INVOICE_OBSERVED'
    ),
    unresolved_attempts AS (
        SELECT DISTINCT ON ((unknown.receipt->>'provider_attempt_id') COLLATE "C") unknown.receipt
        FROM eligible AS unknown
        WHERE unknown.receipt->>'source_kind' = 'APP'
          AND unknown.receipt->>'outcome' = 'UNKNOWN_PROVIDER_OUTCOME'
          AND NOT EXISTS (
              SELECT 1
              FROM eligible AS provider
              WHERE provider.receipt->>'source_kind' = 'PROVIDER'
                AND (provider.receipt->>'provider_attempt_id' = unknown.receipt->>'provider_attempt_id'
                     OR (unknown.receipt->>'provider_generation_id' IS NOT NULL
                         AND provider.receipt->>'provider_generation_id' = unknown.receipt->>'provider_generation_id'))
          )
        ORDER BY (unknown.receipt->>'provider_attempt_id') COLLATE "C",
                 (unknown.receipt->>'source_event_id') COLLATE "C"
    ),
    unresolved_rendered AS (
        SELECT CASE
            WHEN receipt->>'provider_generation_id' IS NULL THEN
                'attempt ' || (receipt->>'provider_attempt_id') || ': UNKNOWN_PROVIDER_OUTCOME with no provider_generation_id; cost is not inferred'
            ELSE
                'attempt ' || (receipt->>'provider_attempt_id') || ': UNKNOWN_PROVIDER_OUTCOME with no linked provider receipt; cost is not inferred'
        END AS item_text
        FROM unresolved_attempts
    ),
    late_exclusions AS (
        SELECT (receipt->>'source_event_id') || ': first_observed_at ' || (receipt->>'first_observed_at')
               || ' is after source cut ' || p_as_known_at_text AS exclusion_text
        FROM period_rows
        WHERE (receipt->>'first_observed_at')::timestamptz > p_as_known_at
    )
    SELECT
        CASE
            WHEN p_bill_per_attempt THEN (
                SELECT count(DISTINCT (receipt->>'provider_attempt_id') COLLATE "C")::integer
                FROM eligible
                WHERE receipt->>'source_kind' = 'APP'
                  AND receipt->>'outcome' = 'APP_OBSERVED_SUCCESS'
            )
            ELSE (
                SELECT count(DISTINCT (receipt->>'logical_request_id') COLLATE "C")::integer
                FROM eligible
                WHERE receipt->>'source_kind' = 'APP'
                  AND receipt->>'outcome' = 'APP_OBSERVED_SUCCESS'
            )
        END,
        COALESCE((
            SELECT sum((receipt->>'known_provider_cost_usd')::numeric(24,12))
            FROM provider_generations
        ), 0)::numeric(24,12),
        COALESCE((
            SELECT sum((receipt->>'known_provider_cost_usd')::numeric(24,12))
            FROM provider_generations
            WHERE receipt->>'logical_request_id' IS NULL
        ), 0)::numeric(24,12),
        COALESCE((
            SELECT jsonb_agg(
                receipt->>'provider_generation_id'
                ORDER BY (receipt->>'provider_generation_id') COLLATE "C"
            )
            FROM provider_generations
        ), '[]'::jsonb),
        COALESCE((SELECT sum(amount) FROM invoice_rows), 0)::numeric(24,12),
        COALESCE((
            SELECT jsonb_agg(source_event_id ORDER BY source_event_id COLLATE "C")
            FROM invoice_rows
        ), '[]'::jsonb),
        COALESCE((
            SELECT jsonb_agg(item_text ORDER BY item_text COLLATE "C")
            FROM unresolved_rendered
        ), '[]'::jsonb),
        COALESCE((
            SELECT jsonb_agg(exclusion_text ORDER BY exclusion_text COLLATE "C")
            FROM late_exclusions
        ), '[]'::jsonb)
    INTO v_billable_units,
         v_known_provider_spend,
         v_unattributed_known_spend,
         v_provider_generation_ids,
         v_invoice_amount,
         v_counted_invoice_event_ids,
         v_unresolved_items,
         v_late_exclusions;

    v_customer_charge := meterproof_round_half_even(
        v_billable_units::numeric * p_unit_price_usd::numeric(24,12),
        2
    )::numeric(24,2);
    v_invoice_delta := (v_invoice_amount - v_customer_charge)::numeric(24,12);
    v_source_exclusions := v_late_exclusions;
    IF p_invoice_exclusion IS NOT NULL THEN
        v_source_exclusions := v_source_exclusions || jsonb_build_array(p_invoice_exclusion);
    END IF;
    SELECT COALESCE(jsonb_agg(exclusion_text ORDER BY exclusion_text COLLATE "C"), '[]'::jsonb)
    INTO v_source_exclusions
    FROM jsonb_array_elements_text(v_source_exclusions) AS exclusions(exclusion_text);

    v_facts := jsonb_build_object(
        'billable_units', v_billable_units,
        'customer_charge_usd', v_customer_charge::text,
        'known_provider_spend_usd', CASE WHEN p_provider_spend_in_scope THEN v_known_provider_spend::text ELSE NULL END,
        'invoice_amount_usd', CASE WHEN p_invoice_in_scope THEN v_invoice_amount::text ELSE NULL END,
        'invoice_delta', CASE WHEN p_invoice_in_scope THEN v_invoice_delta::text ELSE NULL END,
        'unresolved_items', v_unresolved_items,
        'source_exclusions', v_source_exclusions
    );

    IF p_provider_spend_in_scope THEN
        v_facts := v_facts || jsonb_build_object(
            'provider_generation_ids_counted', v_provider_generation_ids,
            'unattributed_known_spend_usd', v_unattributed_known_spend::text
        );
    END IF;
    IF p_invoice_in_scope THEN
        v_facts := v_facts || jsonb_build_object('counted_invoice_source_event_ids', v_counted_invoice_event_ids);
    END IF;

    RETURN QUERY SELECT p_case_id, p_origin, v_facts;
END;
$function$;

CREATE OR REPLACE FUNCTION meterproof_reduce_fixture(p_fixture jsonb, p_bill_per_attempt boolean DEFAULT false)
RETURNS TABLE(case_id text, origin text, facts jsonb)
LANGUAGE plpgsql
AS $function$
DECLARE
    v_fixture_id text;
    v_case_id text;
    v_origin text;
    v_billing_period_id text;
    v_period_start timestamptz;
    v_period_end timestamptz;
    v_as_known_at_text text;
    v_as_known_at timestamptz;
    v_unit_price_usd text;
    v_provider_spend_in_scope boolean;
    v_invoice_in_scope boolean;
    v_invoice_exclusion text;
    v_case jsonb;
BEGIN
    IF p_fixture IS NULL OR jsonb_typeof(p_fixture) <> 'object' THEN
        RAISE EXCEPTION 'fixture must be a JSON object';
    END IF;

    v_fixture_id := p_fixture->>'fixture_id';
    v_origin := p_fixture->>'origin';
    v_billing_period_id := p_fixture #>> '{billing_period,billing_period_id}';
    v_period_start := (p_fixture #>> '{billing_period,start}')::timestamptz;
    v_period_end := (p_fixture #>> '{billing_period,end}')::timestamptz;
    v_as_known_at_text := p_fixture #>> '{source_cut,as_known_at}';
    v_as_known_at := v_as_known_at_text::timestamptz;
    v_unit_price_usd := p_fixture #>> '{price_policy,unit_price_usd}';
    v_provider_spend_in_scope := p_fixture ? 'provider_scope';
    v_invoice_in_scope := COALESCE(
        (p_fixture #>> '{scope,invoice_included}')::boolean,
        jsonb_typeof(p_fixture->'cases') = 'array'
    );
    v_invoice_exclusion := p_fixture #>> '{scope,invoice_exclusion}';

    IF jsonb_typeof(p_fixture->'cases') = 'array' THEN
        FOR v_case IN
            SELECT value
            FROM jsonb_array_elements(p_fixture->'cases')
            ORDER BY (value->>'case_id') COLLATE "C"
        LOOP
            v_case_id := v_case->>'case_id';
            RETURN QUERY
            SELECT *
            FROM meterproof_p1_reduce_case(
                v_case_id,
                v_origin,
                v_billing_period_id,
                v_period_start,
                v_period_end,
                v_as_known_at,
                v_as_known_at_text,
                v_unit_price_usd,
                v_case->'receipts',
                v_invoice_exclusion,
                v_provider_spend_in_scope,
                v_invoice_in_scope,
                p_bill_per_attempt
            );
        END LOOP;
    ELSE
        IF jsonb_typeof(p_fixture->'receipts') <> 'array' THEN
            RAISE EXCEPTION 'fixture must contain a receipts array or a cases array';
        END IF;
        v_case_id := substring(v_fixture_id from '^(F[0-9]+-[A-Z]+)');
        IF v_case_id IS NULL THEN
            v_case_id := v_fixture_id;
        END IF;
        RETURN QUERY
        SELECT *
        FROM meterproof_p1_reduce_case(
            v_case_id,
            v_origin,
            v_billing_period_id,
            v_period_start,
            v_period_end,
            v_as_known_at,
            v_as_known_at_text,
            v_unit_price_usd,
            p_fixture->'receipts',
            v_invoice_exclusion,
            v_provider_spend_in_scope,
            v_invoice_in_scope,
            p_bill_per_attempt
        );
    END IF;
END;
$function$;
