BEGIN;

CREATE SCHEMA cloudgpu_meta;

CREATE TABLE gpu_model (
  model_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  vendor text NOT NULL,
  model_name text NOT NULL,
  vram_gb numeric(12,3) NOT NULL,
  CHECK (vram_gb <> 'NaN'::numeric),
  CHECK (vram_gb > 0)
);

CREATE TABLE plan (
  plan_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_name text NOT NULL,
  model_id bigint NOT NULL REFERENCES gpu_model(model_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  vcpu_count integer NOT NULL,
  ram_gb numeric(12,3) NOT NULL,
  CHECK (ram_gb <> 'NaN'::numeric),
  storage_gb numeric(12,3) NOT NULL,
  CHECK (storage_gb <> 'NaN'::numeric),
  hourly_rate numeric(20,6) NOT NULL,
  CHECK (hourly_rate <> 'NaN'::numeric),
  currency char(3) NOT NULL DEFAULT 'IRR',
  is_active boolean NOT NULL DEFAULT true,
  CHECK (vcpu_count > 0),
  CHECK (ram_gb > 0),
  CHECK (storage_gb > 0),
  CHECK (hourly_rate >= 0),
  CHECK (currency = 'IRR')
);

CREATE TABLE cloudgpu_meta.telegram_receipt (
  update_id bigint PRIMARY KEY,
  reply text NOT NULL
);

CREATE TABLE cloudgpu_meta.telegram_draft (
  user_id bigint PRIMARY KEY,
  flow text NOT NULL CHECK (flow IN ('model', 'plan', 'filter')),
  answers jsonb NOT NULL DEFAULT '[]'::jsonb
);

ALTER TABLE cloudgpu_meta.telegram_receipt ADD COLUMN reply_markup jsonb;

COMMIT;
