"""Sample Meta WhatsApp Cloud API webhook fixtures."""

SAMPLE_TEXT_MESSAGE_WEBHOOK = {
    "object": "whatsapp_business_account",
    "entry": [
        {
            "id": "WABA_ID_12345",
            "changes": [
                {
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {
                            "display_phone_number": "15550234567",
                            "phone_number_id": "PHONE_NUM_ID_987",
                        },
                        "contacts": [
                            {
                                "profile": {"name": "Aarav Sharma"},
                                "wa_id": "919876543210",
                            }
                        ],
                        "messages": [
                            {
                                "from": "919876543210",
                                "id": "wamid.HBgMOTE5ODc2NTQzMjEwFQIAEhgUM0EBQ0RGMjE1NzdCQzg2ODQxOEMA",
                                "timestamp": "1732085000",
                                "text": {"body": "Namaste, I need a website for my dental clinic."},
                                "type": "text",
                            }
                        ],
                    },
                    "field": "messages",
                }
            ],
        }
    ],
}

SAMPLE_AD_REFERRAL_WEBHOOK = {
    "object": "whatsapp_business_account",
    "entry": [
        {
            "id": "WABA_ID_12345",
            "changes": [
                {
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {
                            "display_phone_number": "15550234567",
                            "phone_number_id": "PHONE_NUM_ID_987",
                        },
                        "contacts": [
                            {
                                "profile": {"name": "Priya Patel"},
                                "wa_id": "919811122233",
                            }
                        ],
                        "messages": [
                            {
                                "from": "919811122233",
                                "id": "wamid.AD_REFERRAL_MSG_001",
                                "timestamp": "1732085100",
                                "text": {"body": "Hi, saw your ad for digital marketing package."},
                                "type": "text",
                                "referral": {
                                    "source_type": "ad",
                                    "source_id": "meta_ad_777888999",
                                    "source_url": "https://fb.me/leadpilot_promo",
                                    "headline": "Grow your business with Google & Meta Ads",
                                    "body": "Special 50% discount on first month marketing retainers",
                                    "media_type": "image",
                                    "ctwa_clid": "ctwa_click_id_abc123xyz",
                                },
                            }
                        ],
                    },
                    "field": "messages",
                }
            ],
        }
    ],
}

SAMPLE_DELIVERY_STATUS_WEBHOOK = {
    "object": "whatsapp_business_account",
    "entry": [
        {
            "id": "WABA_ID_12345",
            "changes": [
                {
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {
                            "display_phone_number": "15550234567",
                            "phone_number_id": "PHONE_NUM_ID_987",
                        },
                        "statuses": [
                            {
                                "id": "wamid.OUTBOUND_MSG_123",
                                "status": "delivered",
                                "timestamp": "1732085200",
                                "recipient_id": "919876543210",
                                "conversation": {
                                    "id": "conv_meta_999",
                                    "origin": {"type": "service"},
                                },
                            }
                        ],
                    },
                    "field": "messages",
                }
            ],
        }
    ],
}
