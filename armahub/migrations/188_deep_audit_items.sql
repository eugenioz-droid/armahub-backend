-- Deep Audit: las barras de cada corrida, para bajar su Excel desde la pantalla (30-nov, SPECS §16.4)
--
-- Hasta acá el Excel (con su hoja Barras) sólo salía del script, recién leído de aSa. Ahora la
-- corrida guarda sus barras: {cc: [ítems de aSa]}, y el botón «Excel» arma el mismo libro de ese
-- día. Las corridas anteriores quedan con NULL (su hoja Barras sale vacía). No borra nada.
ALTER TABLE deep_audit ADD COLUMN IF NOT EXISTS items JSONB;
