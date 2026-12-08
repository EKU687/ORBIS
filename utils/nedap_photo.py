import base64
from io import BytesIO
from PIL import Image
import pandas as pd
from zeep.helpers import serialize_object


class NedapPhotoService:
    """Service de récupération de la photo porteur via les méthodes WSDL AEOS v2023.2."""

    def __init__(self, nedap_client):
        self.zeep_client = nedap_client.client

    def get_person_photo(self, carrier_id=None, badge_number=None):
        """Récupère l'image du porteur en interrogeant AEOS."""
        if carrier_id is None and not badge_number:
            return None

        # --- Validation & Conversion Sécurisée de carrier_id (Anti-NaN) ---
        cid = None
        if carrier_id is not None and pd.notna(carrier_id):
            try:
                cid = int(carrier_id)
            except (ValueError, TypeError):
                cid = None

        if not cid and not badge_number:
            return None

        service = self.zeep_client.service

        # --- 1. Appel direct de findCarrierImage(xsd:long) ---
        if hasattr(service, "findCarrierImage") and cid:
            try:
                # Appel direct avec le CarrierID entier selon la signature exacte du WSDL
                response = service.findCarrierImage(cid)
                if response:
                    data = serialize_object(response)

                    # Extraction des images depuis AllImages ou FirstPhoto
                    images_list = (
                        data.get("AllImages", []) if isinstance(data, dict) else []
                    )
                    if images_list:
                        first_img = images_list[0]
                        img_data = (
                            first_img.get("Image")
                            or first_img.get("Picture")
                            or first_img.get("Data")
                        )
                        if img_data:
                            image_bytes = (
                                base64.b64decode(img_data)
                                if isinstance(img_data, str)
                                else img_data
                            )
                            return Image.open(BytesIO(image_bytes))

                    # Fallback sur un champ direct au cas où
                    direct_photo = data.get("FirstPhoto") or data.get("Image")
                    if direct_photo:
                        image_bytes = (
                            base64.b64decode(direct_photo)
                            if isinstance(direct_photo, str)
                            else direct_photo
                        )
                        return Image.open(BytesIO(image_bytes))
            except Exception as e:
                print(f"[NedapPhotoService] Info findCarrierImage ({cid}) : {e}")

        # --- 2. Fallback via findPerson (Structure PersonInfo) ---
        if hasattr(service, "findPerson") and cid:
            try:
                response = service.findPerson(PersonInfo={"Id": cid})
                if response:
                    data = serialize_object(response)
                    data_list = (
                        data.get("Person", []) if isinstance(data, dict) else data
                    )
                    data_list = (
                        data_list if isinstance(data_list, list) else [data_list]
                    )
                    if data_list:
                        person = data_list[0]
                        photo_data = (
                            person.get("Photo")
                            or person.get("Image")
                            or person.get("Picture")
                        )
                        if photo_data:
                            image_bytes = (
                                base64.b64decode(photo_data)
                                if isinstance(photo_data, str)
                                else photo_data
                            )
                            return Image.open(BytesIO(image_bytes))
            except Exception as e:
                print(f"[NedapPhotoService] Info findPerson ({cid}) : {e}")

        return None
