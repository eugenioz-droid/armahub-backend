-- ÍTEMS POR CÓDIGO DE CONTROL (10-dic): la base de la subpestaña «Ítems» de aSa Data.
--
-- aSa trae la cantidad de ítems de cada pedido en getOrderSummary.TotalItems. Su grano es
-- código × diámetro × producto, y el sync ya agrupa por código de control ($apply), así que
-- aquí llega la suma del código. Las filas que existen quedan en NULL hasta que la carga
-- anual de su año vuelva a pasar (POST /programacion/asa/sincronizar-pedidos?anio=N).
--
-- La columna va en la TABLA y la vista se vuelve a crear con ella al final: la lista de
-- columnas de una vista queda fija al crearla (ver 161). CREATE OR REPLACE VIEW sólo
-- acepta columnas nuevas al final, y por eso `items` va última.
ALTER TABLE asa_pedidos_todos ADD COLUMN IF NOT EXISTS items INTEGER;

CREATE OR REPLACE VIEW asa_pedidos WITH (security_invoker = true) AS
    SELECT control_code, asa_job_id, job_name, descr, detail_person, order_date,
           promised_date, estado, kg, anio, visto_el, sync_id, proj_ship_date,
           proj_fab_date, ship_id, sched_estado, planta_vista_el, ultima_mod, items
      FROM asa_pedidos_todos
     WHERE eliminado_el IS NULL;
