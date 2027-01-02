from rest_framework import serializers
from datetime import timedelta

from .models import Announcement, Contact, Enquiry


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = "__all__"
        read_only_fields = ["id", "created_at"]


class EnquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = Enquiry
        fields = "__all__"
        read_only_fields = ["id", "created_at"]


class AnnouncementSerializer(serializers.ModelSerializer):
    recipients = serializers.ListField(
        child=serializers.EmailField(), required=False, default=list
    )
    role_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, write_only=True
    )
    send_to_all = serializers.BooleanField(
        required=False, default=False, write_only=True
    )
    is_landing_page_active = serializers.BooleanField(read_only=True)
    landing_page_expires_at = serializers.SerializerMethodField()

    class Meta:
        model = Announcement
        fields = "__all__"
        read_only_fields = ["id", "landing_page_activated_at", "created_at"]

    def get_landing_page_expires_at(self, obj):
        if obj.show_landing_page and obj.landing_page_activated_at:
            return obj.landing_page_activated_at + timedelta(hours=24)
        return None

    def validate(self, attrs):
        # Only require recipients when creating a new announcement (POST), not when updating (PUT)
        if self.instance is None:
            send_to_all = attrs.get("send_to_all", False)
            role_ids = attrs.get("role_ids", [])
            recipients = attrs.get("recipients", [])

            if not send_to_all and not role_ids and not recipients:
                raise serializers.ValidationError(
                    "Provide 'send_to_all': true, a list of 'role_ids', or explicit 'recipients'."
                )
        return attrs
