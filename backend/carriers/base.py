from abc import ABC, abstractmethod
from typing import Dict, List, Any, Optional


class CarrierProvider(ABC):
    """Interfaccia standard comune per tutti i corrieri integrati su SpedPortal."""

    carrier_id: str = ""
    carrier_name: str = ""

    @abstractmethod
    def is_configured(self) -> bool:
        """Restituisce True se le credenziali API di piattaforma sono presenti."""
        ...

    @abstractmethod
    async def get_rates(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        parcel_type: str = "pacco",
        customs_required: bool = False,
        incoterms: str = "DAP",
        customs_value: float = 0.0,
        customs_currency: str = "EUR",
        hs_code: str = "",
        goods_description: str = "",
        insured_value: float = 0.0,
        saturday_delivery: bool = False,
        residential_delivery: bool = False,
        cod_amount: float = 0.0,
    ) -> List[Dict[str, Any]]:
        """Restituisce la lista di servizi quotati nel formato standard SpedPortal."""
        ...

    @abstractmethod
    async def create_shipment(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient: Dict[str, Any],
        parcels: List[Dict[str, Any]],
        service_type: str,
        parcel_type: str = "pacco",
        goods_description: str = "",
        customs_required: bool = False,
        incoterms: str = "DAP",
        customs_value: float = 0.0,
        customs_currency: str = "EUR",
        hs_code: str = "",
        etd_docs: Optional[List[Dict[str, Any]]] = None,
        insured_value: float = 0.0,
        saturday_delivery: bool = False,
        residential_delivery: bool = False,
        cod_amount: float = 0.0,
    ) -> Dict[str, Any]:
        """Crea la spedizione e restituisce tracking_number e label_pdf_base64."""
        ...

    @abstractmethod
    async def cancel_shipment(
        self,
        *,
        account_number: str,
        tracking_number: str,
        sender_country_code: str = "IT",
    ) -> Dict[str, Any]:
        """Annulla la spedizione prima del ritiro."""
        ...

    @abstractmethod
    async def track_shipment(self, tracking_number: str) -> Optional[Dict[str, Any]]:
        """Restituisce stato aggiornato ed eventi di tracciamento."""
        ...

    async def validate_address(self, address: Dict[str, Any]) -> Dict[str, Any]:
        """Verifica indirizzo e classificazione residenziale/commerciale (opzionale)."""
        return {"supported": False}

    async def schedule_pickup(
        self,
        *,
        account_number: str,
        sender: Dict[str, Any],
        recipient_country: str,
        tracking_number: str,
        package_count: int,
        total_weight: float,
        pickup_date: str,
        ready_time: str = "10:00",
        close_time: str = "18:00",
        remarks: str = "",
    ) -> Dict[str, Any]:
        """Prenota il ritiro del corriere."""
        raise NotImplementedError(f"Prenotazione ritiro non supportata per {self.carrier_id}")

    async def cancel_pickup(
        self,
        *,
        account_number: str,
        confirmation_code: str,
        scheduled_date: str,
        location: str = "",
    ) -> Dict[str, Any]:
        """Annulla un ritiro prenotato."""
        raise NotImplementedError(f"Cancellazione ritiro non supportata per {self.carrier_id}")


_PROVIDER_REGISTRY: Dict[str, CarrierProvider] = {}


def register_provider(provider: CarrierProvider) -> CarrierProvider:
    _PROVIDER_REGISTRY[provider.carrier_id] = provider
    return provider


def get_provider(carrier_id: str) -> Optional[CarrierProvider]:
    return _PROVIDER_REGISTRY.get(carrier_id)


def get_all_providers() -> Dict[str, CarrierProvider]:
    return dict(_PROVIDER_REGISTRY)


def get_live_carrier_ids() -> set:
    return {cid for cid, p in _PROVIDER_REGISTRY.items() if p.is_configured()}
