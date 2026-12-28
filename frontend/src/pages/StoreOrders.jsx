import React, { useEffect, useState, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import {
  Storefront,
  UploadSimple,
  DownloadSimple,
  ArrowsClockwise,
  Plus,
  Trash,
  PencilSimple,
  CheckCircle,
  Warning,
  Truck,
  Package,
  Printer,
  Cube,
  MagnifyingGlass,
  PaperPlaneTilt,
  Table,
  Sparkle,
  Prohibit,
  ArrowRight,
  Info,
  X,
} from "@phosphor-icons/react";

const NONE_VAL = "__none__";

const SOURCE_BADGES = {
  woocommerce: { label: "WooCommerce", cls: "bg-purple-100 text-purple-800 border-purple-200" },
  amazon: { label: "Amazon", cls: "bg-amber-100 text-amber-900 border-amber-200" },
  excel: { label: "Excel / CSV", cls: "bg-emerald-100 text-emerald-800 border-emerald-200" },
};

function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function StoreOrders() {
  const nav = useNavigate();
  const { user, refresh } = useAuth();
  const isInstantBilling = (user?.billing_type || "instant") === "instant" && user?.role !== "super_admin";

  const [tab, setTab] = useState("orders"); // orders | channels
  const [orders, setOrders] = useState([]);
  const [counters, setCounters] = useState({
    total: 0,
    to_ship: 0,
    needs_review: 0,
    shipped: 0,
    ignored: 0,
    amazon_to_confirm: 0,
    writeback_failed: 0,
  });
  const [channels, setChannels] = useState([]);
  const [parcels, setParcels] = useState([]);
  const [carriers, setCarriers] = useState([]);
  const [loading, setLoading] = useState(true);

  // Filtri coda ordini
  const [sourceFilter, setSourceFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("to_ship");
  const [areaFilter, setAreaFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [selectedIds, setSelectedIds] = useState([]);

  // Sync stati
  const [syncingChannelId, setSyncingChannelId] = useState("");
  const [exportingAmazon, setExportingAmazon] = useState(false);
  const [printingBulk, setPrintingBulk] = useState(false);

  // Modale Canale WooCommerce
  const [channelModalOpen, setChannelModalOpen] = useState(false);
  const [editingChannel, setEditingChannel] = useState(null);
  const [chForm, setChForm] = useState({
    name: "",
    store_url: "",
    consumer_key: "",
    consumer_secret: "",
    default_parcel_id: "",
    default_goods_description: "",
  });
  const [savingChannel, setSavingChannel] = useState(false);

  // Modale Import Excel / CSV
  const [excelModalOpen, setExcelModalOpen] = useState(false);
  const [excelFile, setExcelFile] = useState(null);
  const [excelParcelId, setExcelParcelId] = useState("");
  const [excelGoods, setExcelGoods] = useState("");
  const [excelBatchLabel, setExcelBatchLabel] = useState("");
  const [importingExcel, setImportingExcel] = useState(false);

  // Modale Import Amazon (.txt)
  const [amazonModalOpen, setAmazonModalOpen] = useState(false);
  const [amazonFile, setAmazonFile] = useState(null);
  const [amazonParcelId, setAmazonParcelId] = useState("");
  const [amazonGoods, setAmazonGoods] = useState("");
  const [importingAmazon, setImportingAmazon] = useState(false);

  // Modale Modifica singolo ordine
  const [editingOrder, setEditingOrder] = useState(null);
  const [orderForm, setOrderForm] = useState(null);
  const [savingOrder, setSavingOrder] = useState(false);

  // Modale Applica Pacco Massivo
  const [bulkParcelOpen, setBulkParcelOpen] = useState(false);
  const [bulkParcelId, setBulkParcelId] = useState("");
  const [bulkParcelGoods, setBulkParcelGoods] = useState("");
  const [applyingBulkParcel, setApplyingBulkParcel] = useState(false);

  // Modale Quotazione & Spedizione Massiva
  const [bulkShipOpen, setBulkShipOpen] = useState(false);
  const [bulkCarrierMode, setBulkCarrierMode] = useState("auto");
  const [bulkQuoteData, setBulkQuoteData] = useState(null);
  const [bulkQuoting, setBulkQuoting] = useState(false);
  const [bulkShipping, setBulkShipping] = useState(false);
  const [bulkShipResult, setBulkShipResult] = useState(null);

  const loadOrders = async (
    sF = sourceFilter,
    stF = statusFilter,
    aF = areaFilter,
    qTxt = search
  ) => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (sF && sF !== "all") params.set("source", sF);
      if (stF && stF !== "all") params.set("status", stF);
      if (aF && aF !== "all") params.set("area", aF);
      if (qTxt.trim()) params.set("search", qTxt.trim());
      const r = await api.get(`/ecommerce/orders?${params.toString()}`);
      setOrders(r.data?.orders || []);
      if (r.data?.counters) setCounters(r.data.counters);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore caricamento ordini store");
    } finally {
      setLoading(false);
    }
  };

  const loadAuxiliary = async () => {
    api.get("/ecommerce/channels").then((r) => setChannels(r.data || [])).catch(() => {});
    api.get("/parcels").then((r) => {
      const list = r.data || [];
      setParcels(list);
      const def = list.find((p) => p.is_default) || list[0];
      if (def) {
        setExcelParcelId((prev) => prev || def.id);
        setAmazonParcelId((prev) => prev || def.id);
        setBulkParcelId((prev) => prev || def.id);
      }
    }).catch(() => {});
    api.get("/carriers").then((r) => setCarriers(r.data || [])).catch(() => {});
  };

  useEffect(() => {
    loadAuxiliary();
  }, []);

  useEffect(() => {
    loadOrders(sourceFilter, statusFilter, areaFilter, search);
    setSelectedIds([]);
  }, [sourceFilter, statusFilter, areaFilter]);

  const wcChannels = useMemo(
    () => channels.filter((c) => c.channel_type === "woocommerce"),
    [channels]
  );

  const selectedOrders = useMemo(
    () => orders.filter((o) => selectedIds.includes(o.id)),
    [orders, selectedIds]
  );

  const selectedToShipIds = useMemo(
    () => selectedOrders.filter((o) => o.status === "to_ship").map((o) => o.id),
    [selectedOrders]
  );

  const selectedShippedIds = useMemo(
    () => selectedOrders.filter((o) => o.status === "shipped" && o.shipment_id).map((o) => o.shipment_id),
    [selectedOrders]
  );

  const toggleSelectAll = (checked) => {
    if (checked) {
      setSelectedIds(orders.map((o) => o.id));
    } else {
      setSelectedIds([]);
    }
  };

  const toggleSelectOne = (id, checked) => {
    setSelectedIds((prev) => (checked ? [...new Set([...prev, id])] : prev.filter((x) => x !== id)));
  };

  // --- Canali WooCommerce ---
  const openNewWcModal = () => {
    setEditingChannel(null);
    const defPkg = parcels.find((p) => p.is_default) || parcels[0];
    setChForm({
      name: "Il Mio Negozio WooCommerce",
      store_url: "",
      consumer_key: "",
      consumer_secret: "",
      default_parcel_id: defPkg?.id || "",
      default_goods_description: "",
    });
    setChannelModalOpen(true);
  };

  const openEditWcModal = (ch) => {
    setEditingChannel(ch);
    setChForm({
      name: ch.name || "",
      store_url: ch.store_url || "",
      consumer_key: ch.consumer_key || "",
      consumer_secret: "",
      default_parcel_id: ch.default_parcel_id || "",
      default_goods_description: ch.default_goods_description || "",
    });
    setChannelModalOpen(true);
  };

  const saveChannel = async () => {
    if (!chForm.name.trim() || !chForm.store_url.trim()) {
      toast.error("Inserisci il nome e l'URL del negozio WooCommerce");
      return;
    }
    setSavingChannel(true);
    try {
      if (editingChannel) {
        await api.patch(`/ecommerce/channels/${editingChannel.id}`, chForm);
        toast.success("Canale WooCommerce aggiornato");
      } else {
        await api.post("/ecommerce/channels", {
          channel_type: "woocommerce",
          ...chForm,
        });
        toast.success("Canale WooCommerce collegato!");
      }
      setChannelModalOpen(false);
      loadAuxiliary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore salvataggio canale");
    } finally {
      setSavingChannel(false);
    }
  };

  const deleteChannel = async (ch) => {
    if (!window.confirm(`Rimuovere il canale "${ch.name}"? Gli ordini già importati resteranno in archivio.`)) return;
    try {
      await api.delete(`/ecommerce/channels/${ch.id}`);
      toast.success("Canale rimosso");
      loadAuxiliary();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore eliminazione canale");
    }
  };

  const syncChannel = async (ch) => {
    setSyncingChannelId(ch.id);
    try {
      const r = await api.post(`/ecommerce/channels/${ch.id}/sync`);
      toast.success(
        `Sincronizzazione "${ch.name}": ${r.data?.imported || 0} nuovi ordini importati (${r.data?.skipped || 0} già presenti).`
      );
      loadAuxiliary();
      loadOrders();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore sincronizzazione WooCommerce");
    } finally {
      setSyncingChannelId("");
    }
  };

  // --- Import Excel / CSV ---
  const downloadExcelTemplate = async () => {
    try {
      const r = await api.get("/ecommerce/import/excel-template", { responseType: "blob" });
      triggerBlobDownload(r.data, "template-ordini-da-spedire.xlsx");
    } catch {
      toast.error("Errore download template Excel");
    }
  };

  const submitExcelImport = async () => {
    if (!excelFile) {
      toast.error("Seleziona un file .xlsx o .csv");
      return;
    }
    setImportingExcel(true);
    try {
      const fd = new FormData();
      fd.append("file", excelFile);
      if (excelParcelId) fd.append("default_parcel_id", excelParcelId);
      if (excelGoods.trim()) fd.append("default_goods_description", excelGoods.trim());
      if (excelBatchLabel.trim()) fd.append("batch_label", excelBatchLabel.trim());

      const r = await api.post("/ecommerce/import/excel", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      toast.success(
        `Importazione completata: ${r.data?.imported || 0} ordini aggiunti alla coda (${r.data?.skipped || 0} saltati).`
      );
      setExcelModalOpen(false);
      setExcelFile(null);
      setExcelBatchLabel("");
      setStatusFilter("to_ship");
      setTab("orders");
      loadOrders(sourceFilter, "to_ship", areaFilter, search);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore importazione Excel/CSV");
    } finally {
      setImportingExcel(false);
    }
  };

  // --- Import & Export Amazon (Piano B) ---
  const submitAmazonImport = async () => {
    if (!amazonFile) {
      toast.error("Seleziona il file Ordini non spediti (.txt) scaricato da Seller Central");
      return;
    }
    setImportingAmazon(true);
    try {
      const fd = new FormData();
      fd.append("file", amazonFile);
      if (amazonParcelId) fd.append("default_parcel_id", amazonParcelId);
      if (amazonGoods.trim()) fd.append("default_goods_description", amazonGoods.trim());

      const r = await api.post("/ecommerce/import/amazon", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      toast.success(
        `Amazon File Sync: ${r.data?.imported || 0} nuovi ordini importati (${r.data?.skipped || 0} già presenti).`
      );
      setAmazonModalOpen(false);
      setAmazonFile(null);
      setStatusFilter("to_ship");
      setTab("orders");
      loadOrders(sourceFilter, "to_ship", areaFilter, search);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore importazione file Amazon");
    } finally {
      setImportingAmazon(false);
    }
  };

  const exportAmazonConfirm = async (includeConfirmed = false) => {
    setExportingAmazon(true);
    try {
      const r = await api.get(
        `/ecommerce/export/amazon-confirm?include_confirmed=${includeConfirmed ? "true" : "false"}`,
        { responseType: "blob" }
      );
      const ts = new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-");
      triggerBlobDownload(r.data, `amazon-conferma-spedizioni-${ts}.txt`);
      toast.success("File Conferma Spedizioni Amazon scaricato! Caricalo su Seller Central → Carica file relativi agli ordini.");
      loadOrders();
    } catch (err) {
      toast.error("Nessun ordine Amazon spedito da esportare al momento.");
    } finally {
      setExportingAmazon(false);
    }
  };

  // --- Modifica singolo ordine ---
  const openEditOrder = (o) => {
    const rec = o.recipient || {};
    const p0 = (o.parcels && o.parcels[0]) || { length: 30, width: 20, height: 15, weight: 1 };
    setEditingOrder(o);
    setOrderForm({
      company_name: rec.company_name || "",
      reference: rec.reference || "",
      address: rec.address || "",
      postal_code: rec.postal_code || "",
      city: rec.city || "",
      province: rec.province || "",
      country: rec.country || "IT",
      phone: rec.phone || "",
      email: rec.email || "",
      length: p0.length || 30,
      width: p0.width || 20,
      height: p0.height || 15,
      weight: p0.weight || 1,
      goods_description: o.goods_description || "",
      cod_amount: o.cod_amount || 0,
      order_total: o.order_total || 0,
      currency: o.currency || "EUR",
    });
  };

  const applyPresetToOrderForm = (pid) => {
    const found = parcels.find((p) => p.id === pid);
    if (!found) return;
    setOrderForm((f) => ({
      ...f,
      length: found.length,
      width: found.width,
      height: found.height,
      weight: found.weight,
    }));
  };

  const saveEditedOrder = async () => {
    if (!editingOrder || !orderForm) return;
    setSavingOrder(true);
    try {
      await api.patch(`/ecommerce/orders/${editingOrder.id}`, {
        recipient: {
          company_name: orderForm.company_name,
          reference: orderForm.reference,
          address: orderForm.address,
          postal_code: orderForm.postal_code,
          city: orderForm.city,
          province: orderForm.province,
          country: orderForm.country,
          phone: orderForm.phone,
          email: orderForm.email,
        },
        parcels: [
          {
            length: parseFloat(orderForm.length) || 30,
            width: parseFloat(orderForm.width) || 20,
            height: parseFloat(orderForm.height) || 15,
            weight: parseFloat(orderForm.weight) || 1,
          },
        ],
        goods_description: orderForm.goods_description,
        cod_amount: parseFloat(orderForm.cod_amount) || 0,
        order_total: parseFloat(orderForm.order_total) || 0,
        currency: orderForm.currency || "EUR",
      });
      toast.success("Ordine aggiornato");
      setEditingOrder(null);
      loadOrders();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore aggiornamento ordine");
    } finally {
      setSavingOrder(false);
    }
  };

  const updateOrderStatus = async (o, nextStatus) => {
    try {
      await api.patch(`/ecommerce/orders/${o.id}`, { status: nextStatus });
      toast.success(nextStatus === "ignored" ? "Ordine spostato in Ignorati" : "Ordine ripristinato in Da spedire");
      loadOrders();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore aggiornamento stato");
    }
  };

  const deleteOrder = async (o) => {
    if (!window.confirm(`Eliminare l'ordine ${o.external_order_id} dalla coda?`)) return;
    try {
      await api.delete(`/ecommerce/orders/${o.id}`);
      toast.success("Ordine eliminato");
      loadOrders();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore eliminazione ordine");
    }
  };

  const retryWriteback = async (o) => {
    try {
      const r = await api.post(`/ecommerce/orders/${o.id}/retry-writeback`);
      if (r.data?.ok) {
        toast.success("Tracking sincronizzato correttamente su WooCommerce!");
      } else {
        toast.error(r.data?.writeback_message || "Sincronizzazione ancora in errore");
      }
      loadOrders();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore invio tracking");
    }
  };

  const downloadSingleLabel = async (o) => {
    if (!o.shipment_id) return;
    try {
      const r = await api.get(`/shipments/${o.shipment_id}/label`, { responseType: "blob" });
      triggerBlobDownload(r.data, `label-${o.tracking_number || o.external_order_id}.pdf`);
    } catch {
      toast.error("Impossibile scaricare l'etichetta");
    }
  };

  const shipSingleInWizard = (o) => {
    nav("/shipments/new", { state: { fromStoreOrder: o } });
  };

  // --- Azioni massive ---
  const submitBulkApplyParcel = async () => {
    if (!bulkParcelId || selectedToShipIds.length === 0) {
      toast.error("Seleziona un formato da 'I miei pacchi'");
      return;
    }
    setApplyingBulkParcel(true);
    try {
      const r = await api.post("/ecommerce/orders/bulk-apply-parcel", {
        order_ids: selectedToShipIds,
        parcel_id: bulkParcelId,
        goods_description: bulkParcelGoods.trim() || undefined,
      });
      toast.success(`Formato "${r.data?.parcel_name}" applicato a ${r.data?.updated || 0} ordini!`);
      setBulkParcelOpen(false);
      setBulkParcelGoods("");
      loadOrders();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore applicazione pacco massiva");
    } finally {
      setApplyingBulkParcel(false);
    }
  };

  const openBulkShipModal = () => {
    if (selectedToShipIds.length === 0) {
      toast.error("Seleziona almeno un ordine in stato 'Da spedire'");
      return;
    }
    setBulkCarrierMode("auto");
    setBulkQuoteData(null);
    setBulkShipResult(null);
    setBulkShipOpen(true);
    runBulkQuote("auto", selectedToShipIds);
  };

  const runBulkQuote = async (mode = bulkCarrierMode, ids = selectedToShipIds) => {
    setBulkQuoting(true);
    setBulkQuoteData(null);
    try {
      const r = await api.post("/ecommerce/orders/bulk-quote", {
        order_ids: ids,
        carrier_mode: mode,
      });
      setBulkQuoteData(r.data);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore calcolo tariffe massivo");
    } finally {
      setBulkQuoting(false);
    }
  };

  const executeBulkShip = async () => {
    if (!bulkQuoteData || bulkQuoteData.quotable_count === 0) return;
    setBulkShipping(true);
    try {
      const okIds = (bulkQuoteData.items || []).filter((it) => it.ok).map((it) => it.order_id);
      const r = await api.post("/ecommerce/orders/bulk-ship", {
        order_ids: okIds,
        carrier_mode: bulkCarrierMode,
      });
      setBulkShipResult(r.data);
      await refresh();
      toast.success(`Spedizione massiva completata: ${r.data?.succeeded || 0} etichette create!`);
      setSelectedIds([]);
      loadOrders();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore creazione spedizioni massive");
    } finally {
      setBulkShipping(false);
    }
  };

  const downloadBulkLabels = async (shipIds) => {
    const clean = (shipIds || []).filter(Boolean);
    if (clean.length === 0) {
      toast.error("Nessuna etichetta selezionata");
      return;
    }
    setPrintingBulk(true);
    try {
      const r = await api.post(
        "/ecommerce/orders/bulk-labels",
        { shipment_ids: clean },
        { responseType: "blob" }
      );
      const ct = (r.headers?.["content-type"] || "").toLowerCase();
      const ext = ct.includes("zip") ? "zip" : "pdf";
      const ts = new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-");
      triggerBlobDownload(r.data, `etichette-ordini-${ts}.${ext}`);
      toast.success(`Download etichette avviato (${clean.length} spedizioni)`);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Errore stampa etichette massive");
    } finally {
      setPrintingBulk(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-end lg:justify-between gap-4">
        <div>
          <div className="label-caps text-orange-600 mb-1 flex items-center gap-1.5">
            <Storefront size={14} weight="fill" /> E-commerce &amp; Marketplace
          </div>
          <h1 className="text-4xl font-black tracking-tighter text-slate-900" style={{ fontFamily: "Chivo" }}>
            Ordini Store
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Importa ordini da <b>WooCommerce</b>, <b>Amazon (File Sync)</b> o <b>Excel/CSV</b>, applica i tuoi formati pacco e genera le etichette singolarmente o in blocco.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() => setExcelModalOpen(true)}
            className="rounded-sm h-10 bg-white text-xs font-bold"
          >
            <Table size={15} className="mr-1.5 text-emerald-700" /> Importa Excel / CSV
          </Button>
          <Button
            variant="outline"
            onClick={() => setAmazonModalOpen(true)}
            className="rounded-sm h-10 bg-white text-xs font-bold"
          >
            <UploadSimple size={15} className="mr-1.5 text-amber-600" /> Importa Amazon (.txt)
          </Button>
          {counters.amazon_to_confirm > 0 && (
            <Button
              onClick={() => exportAmazonConfirm(false)}
              disabled={exportingAmazon}
              className="bg-amber-600 hover:bg-amber-700 text-white rounded-sm h-10 text-xs font-bold"
            >
              <DownloadSimple size={15} className="mr-1.5" />
              {exportingAmazon ? "Generazione…" : `Esporta Conferma Amazon (${counters.amazon_to_confirm})`}
            </Button>
          )}
        </div>
      </div>

      {/* Tab Navigation */}
      <div className="flex gap-2 border-b border-slate-200 pb-3 flex-wrap">
        <Button
          variant={tab === "orders" ? "default" : "outline"}
          onClick={() => setTab("orders")}
          className={`rounded-sm ${tab === "orders" ? "bg-slate-900" : ""}`}
        >
          <Package size={16} className="mr-2" /> Coda Ordini ({counters.to_ship} da spedire)
        </Button>
        <Button
          variant={tab === "channels" ? "default" : "outline"}
          onClick={() => setTab("channels")}
          className={`rounded-sm ${tab === "channels" ? "bg-slate-900" : ""}`}
        >
          <Storefront size={16} className="mr-2" /> Canali Collegati &amp; Guide ({wcChannels.length} WooCommerce)
        </Button>
      </div>

      {/* ===================== TAB 1: CODA ORDINI ===================== */}
      {tab === "orders" && (
        <div className="space-y-5">
          {/* KPI Rapidi cliccabili */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <button
              type="button"
              onClick={() => setStatusFilter("to_ship")}
              className={`text-left p-4 rounded-sm border transition-all bg-white ${
                statusFilter === "to_ship" ? "border-orange-600 ring-1 ring-orange-600/20" : "border-slate-200 hover:border-slate-300"
              }`}
            >
              <div className="label-caps text-slate-500">Da Spedire</div>
              <div className="text-3xl font-black font-mono text-slate-900 mt-1">{counters.to_ship}</div>
            </button>

            <button
              type="button"
              onClick={() => setStatusFilter("needs_review")}
              className={`text-left p-4 rounded-sm border transition-all bg-white ${
                statusFilter === "needs_review" ? "border-red-500 ring-1 ring-red-500/20" : "border-slate-200 hover:border-slate-300"
              }`}
            >
              <div className="label-caps text-red-700">Dati da Correggere</div>
              <div className="text-3xl font-black font-mono text-red-600 mt-1">{counters.needs_review}</div>
            </button>

            <button
              type="button"
              onClick={() => setStatusFilter("shipped")}
              className={`text-left p-4 rounded-sm border transition-all bg-white ${
                statusFilter === "shipped" ? "border-emerald-600 ring-1 ring-emerald-600/20" : "border-slate-200 hover:border-slate-300"
              }`}
            >
              <div className="label-caps text-emerald-700">Spediti</div>
              <div className="text-3xl font-black font-mono text-emerald-700 mt-1">{counters.shipped}</div>
            </button>

            <button
              type="button"
              onClick={() => setStatusFilter("amazon_to_confirm")}
              className={`text-left p-4 rounded-sm border transition-all bg-white ${
                statusFilter === "amazon_to_confirm" ? "border-amber-600 ring-1 ring-amber-600/20" : "border-slate-200 hover:border-slate-300"
              }`}
            >
              <div className="label-caps text-amber-800">Amazon da Confermare</div>
              <div className="text-3xl font-black font-mono text-amber-700 mt-1">{counters.amazon_to_confirm}</div>
            </button>
          </div>

          {/* Barra Filtri + Sync Rapido WooCommerce */}
          <div className="bg-white border border-slate-200 rounded-sm p-3.5 flex flex-wrap items-center gap-2.5 text-xs">
            <div className="flex items-center gap-1.5 flex-1 min-w-[200px]">
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && loadOrders(sourceFilter, statusFilter, areaFilter, search)}
                placeholder="Cerca n. ordine, destinatario, città, CAP, tracking…"
                className="h-9 rounded-sm text-xs"
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => loadOrders(sourceFilter, statusFilter, areaFilter, search)}
                className="h-9 rounded-sm shrink-0"
              >
                <MagnifyingGlass size={14} />
              </Button>
            </div>

            <Select value={sourceFilter} onValueChange={setSourceFilter}>
              <SelectTrigger className="h-9 w-40 rounded-sm text-xs bg-white">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Tutti i canali</SelectItem>
                <SelectItem value="woocommerce">WooCommerce</SelectItem>
                <SelectItem value="amazon">Amazon (File)</SelectItem>
                <SelectItem value="excel">Excel / CSV</SelectItem>
              </SelectContent>
            </Select>

            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger className="h-9 w-44 rounded-sm text-xs bg-white">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="to_ship">Da spedire</SelectItem>
                <SelectItem value="needs_review">Da correggere</SelectItem>
                <SelectItem value="shipped">Spediti</SelectItem>
                <SelectItem value="amazon_to_confirm">Amazon da confermare</SelectItem>
                <SelectItem value="ignored">Ignorati</SelectItem>
                <SelectItem value="all">Tutti gli stati</SelectItem>
              </SelectContent>
            </Select>

            <Select value={areaFilter} onValueChange={setAreaFilter}>
              <SelectTrigger className="h-9 w-36 rounded-sm text-xs bg-white">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Tutte le aree</SelectItem>
                <SelectItem value="IT">Solo Italia</SelectItem>
                <SelectItem value="EU">Europa UE</SelectItem>
                <SelectItem value="EXTRA_EU">Extra-UE</SelectItem>
              </SelectContent>
            </Select>

            {wcChannels.length > 0 && (
              <Button
                type="button"
                size="sm"
                onClick={() => syncChannel(wcChannels[0])}
                disabled={!!syncingChannelId}
                className="h-9 rounded-sm bg-purple-700 hover:bg-purple-800 text-white text-xs font-bold shrink-0"
              >
                <ArrowsClockwise size={14} className={`mr-1.5 ${syncingChannelId ? "animate-spin" : ""}`} />
                {syncingChannelId ? "Sync…" : "Sincronizza WooCommerce"}
              </Button>
            )}
          </div>

          {/* Barra Azioni Massive (visibile quando >= 1 ordine selezionato) */}
          {selectedIds.length > 0 && (
            <div className="bg-slate-900 text-white rounded-sm p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="font-bold">
                {selectedIds.length} {selectedIds.length === 1 ? "ordine selezionato" : "ordini selezionati"}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {selectedToShipIds.length > 0 && (
                  <>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setBulkParcelOpen(true)}
                      className="h-8 rounded-sm bg-slate-800 border-slate-700 text-white hover:bg-slate-700 text-xs"
                    >
                      <Cube size={14} className="mr-1.5 text-orange-400" /> Applica Pacco ({selectedToShipIds.length})
                    </Button>
                    <Button
                      size="sm"
                      onClick={openBulkShipModal}
                      className="h-8 rounded-sm bg-orange-600 hover:bg-orange-700 text-white text-xs font-bold"
                    >
                      <Sparkle size={14} weight="fill" className="mr-1.5" /> Calcola &amp; Spedisci Massivo ({selectedToShipIds.length})
                    </Button>
                  </>
                )}
                {selectedShippedIds.length > 0 && (
                  <Button
                    size="sm"
                    onClick={() => downloadBulkLabels(selectedShippedIds)}
                    disabled={printingBulk}
                    className="h-8 rounded-sm bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold"
                  >
                    <Printer size={14} className="mr-1.5" />
                    {printingBulk ? "Generazione…" : `Stampa Etichette (${selectedShippedIds.length})`}
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setSelectedIds([])}
                  className="h-8 text-slate-300 hover:text-white hover:bg-slate-800 text-xs"
                >
                  Deseleziona
                </Button>
              </div>
            </div>
          )}

          {/* Tabella Ordini */}
          <div className="bg-white border border-slate-200 rounded-sm overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-left label-caps">
                  <tr>
                    <th className="px-3 py-3 w-9">
                      <Checkbox
                        checked={orders.length > 0 && selectedIds.length === orders.length}
                        onCheckedChange={(v) => toggleSelectAll(!!v)}
                      />
                    </th>
                    <th className="px-3 py-3">Canale &amp; Ordine</th>
                    <th className="px-3 py-3">Destinatario &amp; Destinazione</th>
                    <th className="px-3 py-3">Collo &amp; Contenuto</th>
                    <th className="px-3 py-3">Stato &amp; Sync</th>
                    <th className="px-3 py-3 text-right">Azioni</th>
                  </tr>
                </thead>
                <tbody>
                  {loading && (
                    <tr>
                      <td colSpan={6} className="text-center py-10 text-slate-400">
                        Caricamento ordini…
                      </td>
                    </tr>
                  )}
                  {!loading && orders.length === 0 && (
                    <tr>
                      <td colSpan={6} className="text-center py-12 text-slate-500 space-y-2">
                        <div>Nessun ordine trovato con i filtri attuali.</div>
                        <div className="text-[11px] text-slate-400">
                          Usa i pulsanti in alto per importare un file <b>Excel/CSV</b>, un file <b>Amazon (.txt)</b> oppure collegare il tuo negozio <b>WooCommerce</b>.
                        </div>
                      </td>
                    </tr>
                  )}
                  {!loading &&
                    orders.map((o) => {
                      const srcMeta = SOURCE_BADGES[o.source] || { label: o.source, cls: "bg-slate-100 text-slate-700 border-slate-200" };
                      const rec = o.recipient || {};
                      const p0 = (o.parcels && o.parcels[0]) || { length: 30, width: 20, height: 15, weight: 1 };
                      const checked = selectedIds.includes(o.id);

                      return (
                        <tr
                          key={o.id}
                          className={`border-b border-slate-100 hover:bg-slate-50/60 ${
                            o.data_quality === "error" && o.status === "to_ship" ? "bg-red-50/30" : ""
                          }`}
                        >
                          <td className="px-3 py-3 align-top">
                            <Checkbox
                              checked={checked}
                              onCheckedChange={(v) => toggleSelectOne(o.id, !!v)}
                            />
                          </td>

                          <td className="px-3 py-3 align-top">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span className={`text-[10px] font-bold uppercase px-1.5 py-0.5 rounded-sm border ${srcMeta.cls}`}>
                                {srcMeta.label}
                              </span>
                              <span className="font-mono font-bold text-slate-900">{o.external_order_id}</span>
                            </div>
                            <div className="text-[11px] text-slate-500 mt-0.5 truncate max-w-[180px]" title={o.channel_name}>
                              {o.channel_name}
                            </div>
                            <div className="text-[10px] text-slate-400 font-mono">
                              {(o.order_date || o.created_at || "").slice(0, 16).replace("T", " ")}
                            </div>
                          </td>

                          <td className="px-3 py-3 align-top">
                            <div className="font-bold text-slate-900">{rec.company_name || "—"}</div>
                            <div className="text-slate-600">{rec.address || <span className="text-red-600 font-bold">Indirizzo mancante</span>}</div>
                            <div className="text-slate-600 font-medium">
                              {rec.postal_code} {rec.city} {rec.province} ({rec.country || "IT"})
                            </div>
                            {rec.phone && <div className="text-[11px] text-slate-400">Tel: {rec.phone}</div>}
                            {o.data_issues?.length > 0 && o.status === "to_ship" && (
                              <div
                                className={`mt-1 inline-flex items-center gap-1 text-[10px] font-bold px-1.5 py-0.5 rounded-sm ${
                                  o.data_quality === "error"
                                    ? "bg-red-100 text-red-800 border border-red-200"
                                    : "bg-amber-100 text-amber-900 border border-amber-200"
                                }`}
                              >
                                <Warning size={11} weight="fill" />
                                {o.data_issues.join(" · ")}
                              </div>
                            )}
                          </td>

                          <td className="px-3 py-3 align-top">
                            <div className="font-mono font-bold text-slate-800">
                              {p0.length}×{p0.width}×{p0.height} cm · {p0.weight} kg
                            </div>
                            {o.parcel_preset_name && (
                              <div className="text-[10px] text-slate-500">Formato: {o.parcel_preset_name}</div>
                            )}
                            <div className="text-[11px] text-slate-600 mt-0.5 truncate max-w-[200px]" title={o.goods_description}>
                              {o.goods_description}
                            </div>
                            <div className="flex items-center gap-1.5 flex-wrap mt-1">
                              {o.order_total > 0 && (
                                <span className="text-[10px] font-mono bg-slate-100 text-slate-700 px-1.5 py-0.5 rounded-sm">
                                  Valore: {o.currency || "EUR"} {Number(o.order_total).toFixed(2)}
                                </span>
                              )}
                              {o.cod_amount > 0 && (
                                <span className="text-[10px] font-mono font-bold bg-orange-100 text-orange-800 px-1.5 py-0.5 rounded-sm">
                                  COD € {Number(o.cod_amount).toFixed(2)}
                                </span>
                              )}
                            </div>
                          </td>

                          <td className="px-3 py-3 align-top space-y-1">
                            {o.status === "to_ship" && (
                              <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-blue-50 text-blue-800 border border-blue-200">
                                Da spedire
                              </span>
                            )}
                            {o.status === "shipped" && (
                              <>
                                <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-emerald-100 text-emerald-800 border border-emerald-200">
                                  <CheckCircle size={11} weight="fill" /> Spedito
                                </span>
                                <div className="font-mono font-bold text-slate-900">{o.tracking_number}</div>
                                <div className="text-[11px] text-slate-500">{o.carrier_name}</div>
                                {o.source === "woocommerce" && (
                                  <div className="pt-0.5">
                                    {o.writeback_status === "synced" ? (
                                      <span className="text-[10px] font-bold text-emerald-700">✓ WooCommerce aggiornato</span>
                                    ) : (
                                      <button
                                        type="button"
                                        onClick={() => retryWriteback(o)}
                                        className="text-[10px] font-bold text-red-700 underline hover:text-red-900"
                                        title={o.writeback_message}
                                      >
                                        ⚠ Sync fallita — Riprova
                                      </button>
                                    )}
                                  </div>
                                )}
                                {o.source === "amazon" && (
                                  <div className="pt-0.5">
                                    {o.amazon_confirmed ? (
                                      <span className="text-[10px] font-bold text-emerald-700">✓ File conferma esportato</span>
                                    ) : (
                                      <span className="text-[10px] font-bold text-amber-800">⏳ Da esportare su Amazon</span>
                                    )}
                                  </div>
                                )}
                              </>
                            )}
                            {o.status === "ignored" && (
                              <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-slate-100 text-slate-500">
                                Ignorato
                              </span>
                            )}
                          </td>

                          <td className="px-3 py-3 align-top text-right">
                            <div className="flex items-center justify-end gap-1.5 flex-wrap">
                              {o.status === "to_ship" && (
                                <>
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => openEditOrder(o)}
                                    className="h-8 rounded-sm px-2"
                                    title="Modifica dati indirizzo / collo"
                                  >
                                    <PencilSimple size={14} />
                                  </Button>
                                  <Button
                                    size="sm"
                                    onClick={() => shipSingleInWizard(o)}
                                    className="h-8 rounded-sm bg-orange-600 hover:bg-orange-700 text-white text-xs font-bold px-2.5"
                                  >
                                    Spedisci <ArrowRight size={13} className="ml-1" />
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => updateOrderStatus(o, "ignored")}
                                    className="h-8 rounded-sm px-2 text-slate-400 hover:text-slate-700"
                                    title="Ignora ordine"
                                  >
                                    <Prohibit size={14} />
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => deleteOrder(o)}
                                    className="h-8 rounded-sm px-2 text-slate-400 hover:text-red-600"
                                    title="Elimina"
                                  >
                                    <Trash size={14} />
                                  </Button>
                                </>
                              )}

                              {o.status === "shipped" && (
                                <>
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => downloadSingleLabel(o)}
                                    className="h-8 rounded-sm text-xs px-2.5"
                                  >
                                    <Printer size={14} className="mr-1" /> Etichetta
                                  </Button>
                                  {o.shipment_id && (
                                    <Button
                                      size="sm"
                                      variant="outline"
                                      onClick={() => nav(`/shipments/${o.shipment_id}`)}
                                      className="h-8 rounded-sm text-xs px-2.5"
                                    >
                                      Dettaglio
                                    </Button>
                                  )}
                                </>
                              )}

                              {o.status === "ignored" && (
                                <>
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => updateOrderStatus(o, "to_ship")}
                                    className="h-8 rounded-sm text-xs"
                                  >
                                    Ripristina
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => deleteOrder(o)}
                                    className="h-8 rounded-sm px-2 text-slate-400 hover:text-red-600"
                                  >
                                    <Trash size={14} />
                                  </Button>
                                </>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ===================== TAB 2: CANALI COLLEGATI ===================== */}
      {tab === "channels" && (
        <div className="space-y-6">
          {/* Sezione WooCommerce */}
          <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-purple-100 text-purple-800 border border-purple-200">
                    Integrazione API Diretta
                  </span>
                  <h2 className="text-xl font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>
                    Negozi WooCommerce
                  </h2>
                </div>
                <p className="text-xs text-slate-500 mt-1">
                  Importa in 1 clic gli ordini in stato <b>In lavorazione</b>. Alla creazione della spedizione, SpedPortal marca automaticamente l&apos;ordine come <b>Completato</b> su WooCommerce e invia il codice tracking al cliente.
                </p>
              </div>
              <Button onClick={openNewWcModal} className="bg-orange-600 hover:bg-orange-700 rounded-sm h-10 shrink-0 text-xs font-bold">
                <Plus size={15} className="mr-1.5" /> Collega Negozio WooCommerce
              </Button>
            </div>

            {wcChannels.length === 0 ? (
              <div className="bg-slate-50 border border-dashed border-slate-300 rounded-sm p-6 text-center text-xs text-slate-500">
                Nessun negozio WooCommerce collegato. Clicca su <b>Collega Negozio WooCommerce</b> e inserisci l&apos;URL e le chiavi REST API (Lettura/Scrittura) generate in <i>WooCommerce → Impostazioni → Avanzate → API REST</i>.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {wcChannels.map((ch) => (
                  <div key={ch.id} className="border border-slate-200 rounded-sm p-4 space-y-3 bg-slate-50/40">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-bold text-slate-900">{ch.name}</div>
                        <div className="text-xs font-mono text-slate-500 break-all">{ch.store_url}</div>
                      </div>
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-emerald-100 text-emerald-800">
                        Attivo
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500">
                      Ultimo sync:{" "}
                      <b>{ch.last_sync_at ? ch.last_sync_at.slice(0, 16).replace("T", " ") : "Mai eseguito"}</b>
                      {ch.last_sync_at && ` (${ch.last_sync_count || 0} importati)`}
                    </div>
                    <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-200">
                      <Button
                        size="sm"
                        onClick={() => syncChannel(ch)}
                        disabled={syncingChannelId === ch.id}
                        className="bg-purple-700 hover:bg-purple-800 text-white rounded-sm h-8 text-xs font-bold"
                      >
                        <ArrowsClockwise size={14} className={`mr-1.5 ${syncingChannelId === ch.id ? "animate-spin" : ""}`} />
                        {syncingChannelId === ch.id ? "Sincronizzazione…" : "Sincronizza Ora"}
                      </Button>
                      <div className="flex gap-1">
                        <Button size="sm" variant="outline" onClick={() => openEditWcModal(ch)} className="h-8 rounded-sm px-2">
                          <PencilSimple size={14} />
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => deleteChannel(ch)} className="h-8 rounded-sm px-2 text-red-600">
                          <Trash size={14} />
                        </Button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Sezione Amazon Seller Central (Piano B File Sync) + Excel */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-amber-100 text-amber-900 border border-amber-200">
                    Zero Certificazioni · VTR Safe
                  </span>
                  <h2 className="text-lg font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>
                    Amazon Seller Central (File Sync)
                  </h2>
                </div>
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Importa in 10 secondi il file <b>Ordini non spediti (.txt)</b> da Seller Central, raggruppa automaticamente gli articoli multi-riga e pulisce i numeri di telefono. Dopo la bollettazione, scarica il file <b>Conferma Spedizioni</b> con i codici corriere ufficiali Amazon per proteggere la tua metrica VTR.
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                <Button onClick={() => setAmazonModalOpen(true)} className="bg-slate-900 hover:bg-slate-800 rounded-sm h-9 text-xs font-bold">
                  <UploadSimple size={14} className="mr-1.5" /> Importa Ordini Amazon (.txt)
                </Button>
                <Button
                  variant="outline"
                  onClick={() => exportAmazonConfirm(false)}
                  disabled={exportingAmazon || counters.amazon_to_confirm === 0}
                  className="rounded-sm h-9 text-xs font-bold border-amber-300 text-amber-900 hover:bg-amber-50"
                >
                  <DownloadSimple size={14} className="mr-1.5" />
                  Esporta Conferma ({counters.amazon_to_confirm})
                </Button>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-sm p-6 space-y-4">
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-sm bg-emerald-100 text-emerald-800 border border-emerald-200">
                  Strenne &amp; Ordini Massivi
                </span>
                <h2 className="text-lg font-bold text-slate-900" style={{ fontFamily: "Chivo" }}>
                  Importazione Excel / CSV
                </h2>
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Perfetto per invii promozionali, strenne natalizie o ordini esportati da altri gestionali (Shopify, PrestaShop, ERP). Se nel file mancano peso e dimensioni, SpedPortal applica automaticamente il formato scelto da <b>I miei pacchi</b>.
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                <Button variant="outline" onClick={downloadExcelTemplate} className="rounded-sm h-9 text-xs font-bold">
                  <DownloadSimple size={14} className="mr-1.5" /> Scarica Template Excel
                </Button>
                <Button onClick={() => setExcelModalOpen(true)} className="bg-emerald-700 hover:bg-emerald-800 text-white rounded-sm h-9 text-xs font-bold">
                  <UploadSimple size={14} className="mr-1.5" /> Carica File Excel / CSV
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ===================== MODALI ===================== */}

      {/* Modale Canale WooCommerce */}
      <Dialog open={channelModalOpen} onOpenChange={setChannelModalOpen}>
        <DialogContent className="max-w-lg rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              {editingChannel ? "Modifica Negozio WooCommerce" : "Collega Negozio WooCommerce"}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-sm">
            <div>
              <Label className="label-caps">Nome Negozio*</Label>
              <Input
                value={chForm.name}
                onChange={(e) => setChForm({ ...chForm, name: e.target.value })}
                placeholder="es. Shop Italia WooCommerce"
                className="mt-1 rounded-sm h-10"
              />
            </div>
            <div>
              <Label className="label-caps">URL del Sito WooCommerce*</Label>
              <Input
                value={chForm.store_url}
                onChange={(e) => setChForm({ ...chForm, store_url: e.target.value })}
                placeholder="https://www.tuonegozio.it"
                className="mt-1 rounded-sm h-10 font-mono text-xs"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <Label className="label-caps">Consumer Key (ck_...)*</Label>
                <Input
                  value={chForm.consumer_key}
                  onChange={(e) => setChForm({ ...chForm, consumer_key: e.target.value })}
                  placeholder="ck_xxxxxxxxxxxx"
                  className="mt-1 rounded-sm h-10 font-mono text-xs"
                />
              </div>
              <div>
                <Label className="label-caps">Consumer Secret (cs_...){editingChannel ? " (lascia vuoto per mantenere)" : "*"}</Label>
                <Input
                  type="password"
                  value={chForm.consumer_secret}
                  onChange={(e) => setChForm({ ...chForm, consumer_secret: e.target.value })}
                  placeholder={editingChannel ? "••••••••" : "cs_xxxxxxxxxxxx"}
                  className="mt-1 rounded-sm h-10 font-mono text-xs"
                />
              </div>
            </div>
            <div>
              <Label className="label-caps">Pacco Predefinito da &quot;I miei pacchi&quot;</Label>
              <Select
                value={chForm.default_parcel_id || NONE_VAL}
                onValueChange={(v) => setChForm({ ...chForm, default_parcel_id: v === NONE_VAL ? "" : v })}
              >
                <SelectTrigger className="mt-1 rounded-sm h-10 text-xs bg-white">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE_VAL}>Usa pacco predefinito (o 30×20×15 · 1 kg)</SelectItem>
                  {parcels.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name} ({p.length}×{p.width}×{p.height} cm · {p.weight} kg)
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label className="label-caps">Descrizione Merce Predefinita (opzionale)</Label>
              <Input
                value={chForm.default_goods_description}
                onChange={(e) => setChForm({ ...chForm, default_goods_description: e.target.value })}
                placeholder="Se vuoto usa i nomi prodotti dell'ordine"
                className="mt-1 rounded-sm h-10 text-xs"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <Button variant="outline" onClick={() => setChannelModalOpen(false)} className="rounded-sm">
                Annulla
              </Button>
              <Button onClick={saveChannel} disabled={savingChannel} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {savingChannel ? "Salvataggio…" : "Salva Canale"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Modale Import Excel / CSV */}
      <Dialog open={excelModalOpen} onOpenChange={setExcelModalOpen}>
        <DialogContent className="max-w-lg rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Importa Ordini da Excel / CSV</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-xs">
            <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 flex items-center justify-between gap-2">
              <span className="text-slate-600">
                Usa il nostro modello pronto oppure un tuo file con colonne <b>Destinatario, Indirizzo, CAP, Città, Nazione</b>.
              </span>
              <Button type="button" size="sm" variant="outline" onClick={downloadExcelTemplate} className="h-8 rounded-sm shrink-0">
                <DownloadSimple size={13} className="mr-1" /> Template
              </Button>
            </div>

            <div>
              <Label className="label-caps">File Excel (.xlsx) o CSV*</Label>
              <Input
                type="file"
                accept=".xlsx,.xlsm,.csv,.txt"
                onChange={(e) => setExcelFile(e.target.files?.[0] || null)}
                className="mt-1 rounded-sm h-10 bg-white"
              />
            </div>

            <div>
              <Label className="label-caps">Nome Lotto / Campagna (es. Strenne Natale 2026)</Label>
              <Input
                value={excelBatchLabel}
                onChange={(e) => setExcelBatchLabel(e.target.value)}
                placeholder="Opzionale (se vuoto usa il nome del file)"
                className="mt-1 rounded-sm h-10"
              />
            </div>

            <div>
              <Label className="label-caps">Formato Pacco Predefinito (se mancante nel file)</Label>
              <Select
                value={excelParcelId || NONE_VAL}
                onValueChange={(v) => setExcelParcelId(v === NONE_VAL ? "" : v)}
              >
                <SelectTrigger className="mt-1 rounded-sm h-10 text-xs bg-white">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE_VAL}>Standard (30×20×15 cm · 1 kg)</SelectItem>
                  {parcels.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name} ({p.length}×{p.width}×{p.height} cm · {p.weight} kg)
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div>
              <Label className="label-caps">Contenuto Predefinito (se mancante nel file)</Label>
              <Input
                value={excelGoods}
                onChange={(e) => setExcelGoods(e.target.value)}
                placeholder="es. Cesto Natalizio / Merce varia"
                className="mt-1 rounded-sm h-10"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <Button variant="outline" onClick={() => setExcelModalOpen(false)} className="rounded-sm">
                Annulla
              </Button>
              <Button onClick={submitExcelImport} disabled={importingExcel} className="bg-emerald-700 hover:bg-emerald-800 text-white rounded-sm">
                {importingExcel ? "Importazione…" : "Importa nella Coda"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Modale Import Amazon (.txt) */}
      <Dialog open={amazonModalOpen} onOpenChange={setAmazonModalOpen}>
        <DialogContent className="max-w-lg rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>Importa Ordini Amazon (File Sync)</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-xs">
            <div className="bg-amber-50 border border-amber-200 rounded-sm p-3 text-amber-950 space-y-1">
              <div className="font-bold flex items-center gap-1.5">
                <Info size={14} weight="fill" className="text-amber-700" /> Come scaricare il file da Seller Central:
              </div>
              <ol className="list-decimal pl-4 space-y-0.5">
                <li>Apri <b>Amazon Seller Central → Ordini → Report sugli ordini</b>.</li>
                <li>Vai nella scheda <b>Ordini non spediti</b> e clicca <b>Richiedi report</b>.</li>
                <li>Scarica il file <code>.txt</code> e caricalo qui sotto.</li>
              </ol>
            </div>

            <div>
              <Label className="label-caps">File Report Ordini Non Spediti (.txt)*</Label>
              <Input
                type="file"
                accept=".txt,.tsv,.csv"
                onChange={(e) => setAmazonFile(e.target.files?.[0] || null)}
                className="mt-1 rounded-sm h-10 bg-white"
              />
            </div>

            <div>
              <Label className="label-caps">Formato Pacco Predefinito da &quot;I miei pacchi&quot;</Label>
              <Select
                value={amazonParcelId || NONE_VAL}
                onValueChange={(v) => setAmazonParcelId(v === NONE_VAL ? "" : v)}
              >
                <SelectTrigger className="mt-1 rounded-sm h-10 text-xs bg-white">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE_VAL}>Standard (30×20×15 cm · 1 kg)</SelectItem>
                  {parcels.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name} ({p.length}×{p.width}×{p.height} cm · {p.weight} kg)
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div>
              <Label className="label-caps">Descrizione Merce Alternativa (opzionale)</Label>
              <Input
                value={amazonGoods}
                onChange={(e) => setAmazonGoods(e.target.value)}
                placeholder="Se vuoto usa i titoli prodotto presenti nel file Amazon"
                className="mt-1 rounded-sm h-10"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <Button variant="outline" onClick={() => setAmazonModalOpen(false)} className="rounded-sm">
                Annulla
              </Button>
              <Button onClick={submitAmazonImport} disabled={importingAmazon} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                {importingAmazon ? "Importazione…" : "Importa Ordini Amazon"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Modale Modifica Ordine Inline */}
      <Dialog open={!!editingOrder} onOpenChange={(v) => !v && setEditingOrder(null)}>
        <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              Modifica Ordine · {editingOrder?.external_order_id}
            </DialogTitle>
          </DialogHeader>
          {orderForm && (
            <div className="space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <Label className="label-caps">Destinatario / Ragione Sociale*</Label>
                  <Input
                    value={orderForm.company_name}
                    onChange={(e) => setOrderForm({ ...orderForm, company_name: e.target.value })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div>
                  <Label className="label-caps">Riferimento</Label>
                  <Input
                    value={orderForm.reference}
                    onChange={(e) => setOrderForm({ ...orderForm, reference: e.target.value })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div className="sm:col-span-2">
                  <Label className="label-caps">Indirizzo (Via e Civico)*</Label>
                  <Input
                    value={orderForm.address}
                    onChange={(e) => setOrderForm({ ...orderForm, address: e.target.value })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div>
                  <Label className="label-caps">CAP*</Label>
                  <Input
                    value={orderForm.postal_code}
                    onChange={(e) => setOrderForm({ ...orderForm, postal_code: e.target.value })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div>
                  <Label className="label-caps">Città*</Label>
                  <Input
                    value={orderForm.city}
                    onChange={(e) => setOrderForm({ ...orderForm, city: e.target.value })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div>
                  <Label className="label-caps">Provincia (2 car.)</Label>
                  <Input
                    maxLength={2}
                    value={orderForm.province}
                    onChange={(e) => setOrderForm({ ...orderForm, province: e.target.value.toUpperCase() })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div>
                  <Label className="label-caps">Nazione (ISO 2)*</Label>
                  <Input
                    maxLength={2}
                    value={orderForm.country}
                    onChange={(e) => setOrderForm({ ...orderForm, country: e.target.value.toUpperCase() })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div>
                  <Label className="label-caps">Telefono</Label>
                  <Input
                    value={orderForm.phone}
                    onChange={(e) => setOrderForm({ ...orderForm, phone: e.target.value })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
                <div>
                  <Label className="label-caps">Email</Label>
                  <Input
                    value={orderForm.email}
                    onChange={(e) => setOrderForm({ ...orderForm, email: e.target.value })}
                    className="mt-1 h-9 rounded-sm"
                  />
                </div>
              </div>

              <div className="border-t border-slate-200 pt-3 space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <span className="label-caps text-orange-600">Dimensioni &amp; Peso Collo</span>
                  {parcels.length > 0 && (
                    <Select onValueChange={applyPresetToOrderForm}>
                      <SelectTrigger className="h-8 w-60 rounded-sm text-xs bg-white">
                        <SelectValue placeholder="Applica da I miei pacchi…" />
                      </SelectTrigger>
                      <SelectContent>
                        {parcels.map((p) => (
                          <SelectItem key={p.id} value={p.id}>
                            {p.name} ({p.length}×{p.width}×{p.height} · {p.weight}kg)
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  <div>
                    <Label className="label-caps">Lung. (cm)</Label>
                    <Input type="number" step="0.5" min="1" value={orderForm.length} onChange={(e) => setOrderForm({ ...orderForm, length: e.target.value })} className="mt-1 h-9 rounded-sm font-mono" />
                  </div>
                  <div>
                    <Label className="label-caps">Larg. (cm)</Label>
                    <Input type="number" step="0.5" min="1" value={orderForm.width} onChange={(e) => setOrderForm({ ...orderForm, width: e.target.value })} className="mt-1 h-9 rounded-sm font-mono" />
                  </div>
                  <div>
                    <Label className="label-caps">Alt. (cm)</Label>
                    <Input type="number" step="0.5" min="1" value={orderForm.height} onChange={(e) => setOrderForm({ ...orderForm, height: e.target.value })} className="mt-1 h-9 rounded-sm font-mono" />
                  </div>
                  <div>
                    <Label className="label-caps">Peso (kg)*</Label>
                    <Input type="number" step="0.1" min="0.1" value={orderForm.weight} onChange={(e) => setOrderForm({ ...orderForm, weight: e.target.value })} className="mt-1 h-9 rounded-sm font-mono font-bold" />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <div className="sm:col-span-1">
                    <Label className="label-caps">Contrassegno COD (€)</Label>
                    <Input type="number" step="0.01" min="0" value={orderForm.cod_amount} onChange={(e) => setOrderForm({ ...orderForm, cod_amount: e.target.value })} className="mt-1 h-9 rounded-sm font-mono" />
                  </div>
                  <div className="sm:col-span-2">
                    <Label className="label-caps">Descrizione Merce</Label>
                    <Input value={orderForm.goods_description} onChange={(e) => setOrderForm({ ...orderForm, goods_description: e.target.value })} className="mt-1 h-9 rounded-sm" />
                  </div>
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
                <Button variant="outline" onClick={() => setEditingOrder(null)} className="rounded-sm">
                  Annulla
                </Button>
                <Button onClick={saveEditedOrder} disabled={savingOrder} className="bg-orange-600 hover:bg-orange-700 rounded-sm">
                  {savingOrder ? "Salvataggio…" : "Salva Modifiche"}
                </Button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Modale Applica Pacco Massivo */}
      <Dialog open={bulkParcelOpen} onOpenChange={setBulkParcelOpen}>
        <DialogContent className="max-w-md rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              Applica Formato Pacco a {selectedToShipIds.length} Ordini
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-4 text-xs">
            {parcels.length === 0 ? (
              <div className="bg-amber-50 border border-amber-200 rounded-sm p-3 text-amber-900">
                Non hai ancora salvato nessun imballo in <b>I miei pacchi</b>. Creane uno prima nella sezione <i>I miei pacchi</i>.
              </div>
            ) : (
              <>
                <div>
                  <Label className="label-caps">Seleziona da &quot;I miei pacchi&quot;*</Label>
                  <Select value={bulkParcelId} onValueChange={setBulkParcelId}>
                    <SelectTrigger className="mt-1 h-10 rounded-sm bg-white text-xs">
                      <SelectValue placeholder="Scegli un formato pacco…" />
                    </SelectTrigger>
                    <SelectContent>
                      {parcels.map((p) => (
                        <SelectItem key={p.id} value={p.id}>
                          {p.name} ({p.length}×{p.width}×{p.height} cm · {p.weight} kg)
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <Label className="label-caps">Sovrascrivi Descrizione Merce (opzionale)</Label>
                  <Input
                    value={bulkParcelGoods}
                    onChange={(e) => setBulkParcelGoods(e.target.value)}
                    placeholder="Lascia vuoto per mantenere la descrizione attuale di ogni ordine"
                    className="mt-1 h-10 rounded-sm"
                  />
                </div>
              </>
            )}
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <Button variant="outline" onClick={() => setBulkParcelOpen(false)} className="rounded-sm">
                Annulla
              </Button>
              <Button
                onClick={submitBulkApplyParcel}
                disabled={applyingBulkParcel || parcels.length === 0}
                className="bg-orange-600 hover:bg-orange-700 rounded-sm"
              >
                {applyingBulkParcel ? "Applicazione…" : "Applica a Selezionati"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Modale Quotazione & Spedizione Massiva */}
      <Dialog open={bulkShipOpen} onOpenChange={setBulkShipOpen}>
        <DialogContent className="max-w-3xl max-h-[90vh] overflow-y-auto rounded-sm">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "Chivo" }}>
              Spedizione Massiva ({selectedToShipIds.length} ordini)
            </DialogTitle>
          </DialogHeader>

          <div className="space-y-4 text-xs">
            {!bulkShipResult && (
              <>
                <div className="bg-slate-50 border border-slate-200 rounded-sm p-3 flex flex-wrap items-end justify-between gap-3">
                  <div className="flex-1 min-w-[220px]">
                    <Label className="label-caps text-[10px]">Selezione Corriere</Label>
                    <Select
                      value={bulkCarrierMode}
                      onValueChange={(v) => {
                        setBulkCarrierMode(v);
                        runBulkQuote(v, selectedToShipIds);
                      }}
                    >
                      <SelectTrigger className="mt-1 h-9 rounded-sm bg-white text-xs font-semibold">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="auto">Automatica (rispetta Regole Routing / Più conveniente)</SelectItem>
                        {carriers.map((c) => (
                          <SelectItem key={c.id} value={c.id}>
                            Forza Corriere: {c.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => runBulkQuote(bulkCarrierMode, selectedToShipIds)}
                    disabled={bulkQuoting}
                    className="h-9 rounded-sm bg-white"
                  >
                    <ArrowsClockwise size={14} className={`mr-1.5 ${bulkQuoting ? "animate-spin" : ""}`} />
                    Ricalcola
                  </Button>
                </div>

                {isInstantBilling && (
                  <div className="bg-amber-50 border border-amber-300 rounded-sm p-3 text-amber-950">
                    <b>Modalità Pagamento Istantaneo attiva:</b> la spedizione massiva in blocco è disponibile solo per account <b>Prepagato (Wallet)</b> o <b>Fine Mese</b>. Puoi comunque consultare la stima qui sotto e spedire gli ordini singolarmente dal pulsante <b>Spedisci</b>.
                  </div>
                )}

                {bulkQuoting && (
                  <div className="py-8 text-center text-slate-500">
                    Calcolo tariffe per {selectedToShipIds.length} ordini in corso…
                  </div>
                )}

                {bulkQuoteData && !bulkQuoting && (
                  <>
                    <div className="grid grid-cols-3 gap-3">
                      <div className="bg-emerald-50 border border-emerald-200 rounded-sm p-3">
                        <div className="label-caps text-emerald-800">Pronti all&apos;emissione</div>
                        <div className="text-2xl font-black font-mono text-emerald-800 mt-0.5">{bulkQuoteData.quotable_count}</div>
                      </div>
                      <div className="bg-amber-50 border border-amber-200 rounded-sm p-3">
                        <div className="label-caps text-amber-800">Da gestire a parte</div>
                        <div className="text-2xl font-black font-mono text-amber-800 mt-0.5">{bulkQuoteData.failed_count}</div>
                      </div>
                      <div className="bg-slate-900 text-white rounded-sm p-3">
                        <div className="label-caps text-orange-400">Totale Stimato (IVA escl.)</div>
                        <div className="text-2xl font-black font-mono mt-0.5">€ {Number(bulkQuoteData.total_price || 0).toFixed(2)}</div>
                      </div>
                    </div>

                    <div className="border border-slate-200 rounded-sm overflow-hidden max-h-72 overflow-y-auto">
                      <table className="w-full text-left">
                        <thead className="bg-slate-50 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                          <tr>
                            <th className="p-2">Ordine</th>
                            <th className="p-2">Destinatario</th>
                            <th className="p-2">Corriere / Esito</th>
                            <th className="p-2 text-right">Prezzo (€)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(bulkQuoteData.items || []).map((it) => (
                            <tr key={it.order_id} className="border-t border-slate-100">
                              <td className="p-2 font-mono font-bold">{it.external_order_id}</td>
                              <td className="p-2">
                                <div className="font-semibold text-slate-900">{it.recipient_name}</div>
                                <div className="text-[10px] text-slate-500">{it.destination}</div>
                              </td>
                              <td className="p-2">
                                {it.ok ? (
                                  <span className="font-semibold text-emerald-800">
                                    {it.carrier_name} ({it.transit_days} gg · {it.billed_weight} kg)
                                  </span>
                                ) : (
                                  <span className="text-red-700 font-semibold">{it.error}</span>
                                )}
                              </td>
                              <td className="p-2 text-right font-mono font-bold">
                                {it.ok ? `€ ${Number(it.price).toFixed(2)}` : "—"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>

                    <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
                      <Button variant="outline" onClick={() => setBulkShipOpen(false)} className="rounded-sm">
                        Chiudi
                      </Button>
                      {!isInstantBilling && bulkQuoteData.quotable_count > 0 && (
                        <Button
                          onClick={executeBulkShip}
                          disabled={bulkShipping}
                          className="bg-orange-600 hover:bg-orange-700 rounded-sm font-bold"
                        >
                          <Truck size={15} className="mr-1.5" />
                          {bulkShipping
                            ? "Creazione etichette in corso…"
                            : `Conferma & Crea ${bulkQuoteData.quotable_count} Spedizioni (€ ${Number(bulkQuoteData.total_price || 0).toFixed(2)})`}
                        </Button>
                      )}
                    </div>
                  </>
                )}
              </>
            )}

            {bulkShipResult && (
              <div className="space-y-4">
                <div className="bg-emerald-50 border border-emerald-200 rounded-sm p-4 text-center space-y-2">
                  <CheckCircle size={32} weight="fill" className="text-emerald-600 mx-auto" />
                  <div className="text-lg font-black text-emerald-950" style={{ fontFamily: "Chivo" }}>
                    {bulkShipResult.succeeded} spedizioni create con successo
                  </div>
                  {bulkShipResult.failed > 0 && (
                    <div className="text-xs text-amber-800 font-semibold">
                      {bulkShipResult.failed} ordini non sono stati emessi (verifica i dettagli sotto).
                    </div>
                  )}
                </div>

                <div className="border border-slate-200 rounded-sm overflow-hidden max-h-64 overflow-y-auto">
                  <table className="w-full text-left">
                    <thead className="bg-slate-50 border-b border-slate-200 text-[10px] uppercase text-slate-500">
                      <tr>
                        <th className="p-2">Ordine</th>
                        <th className="p-2">Esito</th>
                        <th className="p-2">Tracking</th>
                        <th className="p-2 text-right">Prezzo</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(bulkShipResult.results || []).map((r) => (
                        <tr key={r.order_id} className="border-t border-slate-100">
                          <td className="p-2 font-mono font-bold">{r.external_order_id}</td>
                          <td className="p-2">
                            {r.ok ? (
                              <span className="text-emerald-700 font-bold">{r.carrier_name}</span>
                            ) : (
                              <span className="text-red-700 font-semibold">{r.error}</span>
                            )}
                          </td>
                          <td className="p-2 font-mono">{r.tracking_number || "—"}</td>
                          <td className="p-2 text-right font-mono font-bold">
                            {r.ok ? `€ ${Number(r.price || 0).toFixed(2)}` : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
                  <Button variant="outline" onClick={() => setBulkShipOpen(false)} className="rounded-sm">
                    Chiudi
                  </Button>
                  {bulkShipResult.shipment_ids?.length > 0 && (
                    <Button
                      onClick={() => downloadBulkLabels(bulkShipResult.shipment_ids)}
                      disabled={printingBulk}
                      className="bg-orange-600 hover:bg-orange-700 rounded-sm font-bold"
                    >
                      <Printer size={15} className="mr-1.5" />
                      {printingBulk ? "Preparazione…" : `Stampa Tutte le Etichette (${bulkShipResult.shipment_ids.length})`}
                    </Button>
                  )}
                </div>
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
