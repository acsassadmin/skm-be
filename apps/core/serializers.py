from rest_framework import serializers
from .models import Contact, Enquiry,Announcement


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = '__all__'
        read_only_fields = ['id', 'created_at']

class EnquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = Enquiry
        fields = '__all__'
        read_only_fields = ['id', 'created_at']

class AnnouncementSerializer(serializers.ModelSerializer):
    recipients = serializers.ListField(
        child=serializers.EmailField(),
        required=False,
        default=list
    )
    role_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        write_only=True
    )
    send_to_all = serializers.BooleanField(
        required=False,
        default=False,
        write_only=True
    )

    class Meta:
        model = Announcement
        fields = '__all__'

    def validate(self, attrs):
        send_to_all = attrs.get('send_to_all', False)
        role_ids = attrs.get('role_ids', [])
        recipients = attrs.get('recipients', [])

        if not send_to_all and not role_ids and not recipients:
            raise serializers.ValidationError(
                "Provide 'send_to_all': true, a list of 'role_ids', or explicit 'recipients'."
            )
        return attrs

