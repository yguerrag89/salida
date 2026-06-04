create table if not exists orders (
  order_id text primary key,
  customer_name text,
  source_file text,
  destination_location text,
  status text not null default 'pendiente',
  total_boxes integer not null default 0,
  ready_boxes integer not null default 0,
  missing_boxes integer not null default 0,
  review_boxes integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists boxes (
  id bigserial primary key,
  order_id text not null references orders(order_id) on delete cascade,
  barcode text not null,
  base_code text not null,
  sequence_no integer not null,
  source_qr text,
  warehouse text,
  container text,
  cbm numeric,
  wms_sku text,
  box_type_no text,
  origin_cell text,
  origin_area text,
  available_stock numeric,
  locked_inventory numeric,
  status text not null,
  suggestions jsonb not null default '[]'::jsonb,
  confirmed_origin_cell text,
  scanned_by text,
  scanned_at timestamptz,
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(order_id, barcode)
);

create table if not exists scans (
  id bigserial primary key,
  order_id text not null,
  barcode text not null,
  operator text not null,
  result text not null,
  message text,
  origin_cell text,
  created_at timestamptz not null default now()
);

create index if not exists idx_boxes_order_status on boxes(order_id, status);
create index if not exists idx_boxes_barcode on boxes(barcode);
create index if not exists idx_scans_order_created on scans(order_id, created_at desc);

