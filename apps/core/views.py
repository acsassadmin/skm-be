import threading

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import IsAdminUser, AllowAny
from rest_framework.views import APIView

from utils.email_service import send_announcement_in_background

# from utils import success_response, error_response
from utils.filters import apply_search_and_filters
from utils.responses import error_response, success_response

from .models import Announcement, Contact, Enquiry
from .serializers import AnnouncementSerializer, ContactSerializer, EnquirySerializer

User = get_user_model()


class HealthApiView(APIView):
    def get(self, request):
        return success_response(
            message="Everything works!!!", status_code=status.HTTP_200_OK
        )


class ContactAPIView(APIView):
    # def get_permissions(self):
    #     # Allow anyone to submit the form (POST), restrict GET and DELETE to admins
    #     if self.request.method == 'POST':
    #         return [AllowAny()]
    #     return [IsAdminUser()]

    def get(self, request, *args, **kwargs):
        contact_id = request.query_params.get("id")

        if contact_id:
            try:
                contact = Contact.objects.get(pk=contact_id)
            except (Contact.DoesNotExist, ValueError):
                return error_response(
                    message="Contact message not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            serializer = ContactSerializer(contact)
            return success_response(
                data=serializer.data, message="Contact message retrieved successfully."
            )

        contacts = Contact.objects.all()
        contacts = apply_search_and_filters(
            queryset=contacts,
            request=request,
            search_fields=("full_name", "email_address", "message"),
        )
        serializer = ContactSerializer(contacts, many=True)
        return success_response(
            data=serializer.data, message="Contact messages retrieved successfully."
        )

    def post(self, request, *args, **kwargs):
        serializer = ContactSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return success_response(
                data=serializer.data,
                message="Your message has been sent successfully.",
                status_code=status.HTTP_201_CREATED,
            )
        return error_response(
            errors=serializer.errors,
            message="Please correct the errors below.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def put(self, request, *args, **kwargs):
        contact_id = request.query_params.get("id")

        if not contact_id:
            return error_response(
                message="Query parameter 'id' is required for update.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        try:
            contact = Contact.objects.get(pk=contact_id)
        except (Contact.DoesNotExist, ValueError):
            return error_response(
                message="Contact message not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        serializer = ContactSerializer(contact, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return success_response(
                data=serializer.data,
                message="Contact message updated successfully.",
                status_code=status.HTTP_200_OK,
            )
        return error_response(
            errors=serializer.errors,
            message="Please correct the errors below.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def delete(self, request, *args, **kwargs):
        contact_id = request.query_params.get("id")

        if not contact_id:
            return error_response(
                message="Query parameter 'id' is required for deletion.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        try:
            contact = Contact.objects.get(pk=contact_id)
        except (Contact.DoesNotExist, ValueError):
            return error_response(
                message="Contact message not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        contact.delete()
        return success_response(
            message="Contact message deleted successfully.",
            status_code=status.HTTP_200_OK,
        )


class EnquiryAPIView(APIView):
    def get(self, request, *args, **kwargs):
        enquiry_id = request.query_params.get("id")

        if enquiry_id:
            try:
                enquiry = Enquiry.objects.get(pk=enquiry_id)
            except (Enquiry.DoesNotExist, ValueError):
                return error_response(
                    message="Enquiry not found.", status_code=status.HTTP_404_NOT_FOUND
                )
            serializer = EnquirySerializer(enquiry)
            return success_response(
                data=serializer.data, message="Enquiry retrieved successfully."
            )

        enquiries = Enquiry.objects.all()
        enquiries = apply_search_and_filters(
            queryset=enquiries,
            request=request,
            search_fields=[
                "full_name",
                "email_address",
                "phone_number",
                "company_name",
                "message",
            ],
            filter_fields={
                "referral": "how_did_you_hear_about_us",
                "subject": "subject",
            },
        )
        serializer = EnquirySerializer(enquiries, many=True)
        return success_response(
            data=serializer.data, message="Enquiries retrieved successfully."
        )

    def post(self, request, *args, **kwargs):
        serializer = EnquirySerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return success_response(
                data=serializer.data,
                message="Your enquiry has been submitted successfully.",
                status_code=status.HTTP_201_CREATED,
            )
        return error_response(
            errors=serializer.errors,
            message="Please correct the errors below.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def put(self, request, *args, **kwargs):
        enquiry_id = request.query_params.get("id")

        if not enquiry_id:
            return error_response(
                message="Query parameter 'id' is required for update.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        try:
            enquiry = Enquiry.objects.get(pk=enquiry_id)
        except (Enquiry.DoesNotExist, ValueError):
            return error_response(
                message="Enquiry not found.", status_code=status.HTTP_404_NOT_FOUND
            )

        serializer = EnquirySerializer(enquiry, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return success_response(
                data=serializer.data,
                message="Enquiry updated successfully.",
                status_code=status.HTTP_200_OK,
            )
        return error_response(
            errors=serializer.errors,
            message="Please correct the errors below.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def delete(self, request, *args, **kwargs):
        enquiry_id = request.query_params.get("id")

        if not enquiry_id:
            return error_response(
                message="Query parameter 'id' is required for deletion.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        try:
            enquiry = Enquiry.objects.get(pk=enquiry_id)
        except (Enquiry.DoesNotExist, ValueError):
            return error_response(
                message="Enquiry not found.", status_code=status.HTTP_404_NOT_FOUND
            )

        enquiry.delete()
        return success_response(
            message="Enquiry deleted successfully.", status_code=status.HTTP_200_OK
        )


class AnnouncementAPIView(APIView):
    def get_permissions(self):
        # Allow public access when fetching active landing-page announcements (?landing_page=true)
        if (
            self.request.method == "GET"
            and self.request.query_params.get("landing_page", "").lower() == "true"
        ):
            return [AllowAny()]
        return [IsAdminUser()]

    def get(self, request, *args, **kwargs):
        # Automatically deactivate any announcement whose 24-hour landing page window has expired
        Announcement.objects.sync_expired_landing_pages()

        announcement_id = request.query_params.get("id")
        landing_page_only = request.query_params.get("landing_page", "").lower() == "true"

        if announcement_id:
            try:
                announcement = Announcement.objects.get(pk=announcement_id)
            except (Announcement.DoesNotExist, ValueError):
                return error_response(
                    message="Announcement not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            serializer = AnnouncementSerializer(announcement)
            return success_response(
                data=serializer.data, message="Announcement retrieved successfully."
            )

        if landing_page_only:
            announcements = Announcement.objects.active_on_landing_page().order_by(
                "-landing_page_activated_at"
            )
        else:
            announcements = Announcement.objects.all().order_by("-created_at")

        announcements = apply_search_and_filters(
            queryset=announcements,
            request=request,
            search_fields=("subject", "title", "announcement"),
        )
        serializer = AnnouncementSerializer(announcements, many=True)
        return success_response(
            data=serializer.data, message="Announcements retrieved successfully."
        )

    def post(self, request, *args, **kwargs):
        serializer = AnnouncementSerializer(data=request.data)
        if serializer.is_valid():
            send_to_all = serializer.validated_data.pop("send_to_all", False)
            role_ids = serializer.validated_data.pop("role_ids", [])
            manual_recipients = serializer.validated_data.get("recipients", [])

            users_qs = (
                User.objects.filter(is_active=True)
                .exclude(email__isnull=True)
                .exclude(email__exact="")
            )

            if send_to_all:
                recipient_emails = list(
                    users_qs.values_list("email", flat=True).distinct()
                )
            elif role_ids:
                recipient_emails = list(
                    users_qs.filter(role_id__in=role_ids)
                    .values_list("email", flat=True)
                    .distinct()
                )
            else:
                recipient_emails = manual_recipients

            if not recipient_emails:
                return error_response(
                    message="No active users with valid email addresses found for the selected criteria.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

            instance = serializer.save(recipients=recipient_emails)

            context = {
                "subject": instance.subject,
                "preheader": request.data.get("preheader", instance.title),
                "company_name": request.data.get("company_name", "Platform"),
                "badge_text": instance.badge_text,
                "date_label": request.data.get("date_label", "Official Update"),
                "title": instance.title,
                "announcement": instance.announcement,
                "highlights_title": request.data.get("highlights_title", "What's New"),
                "highlights": request.data.get("highlights", []),
                "action_url": instance.action_url,
                "action_text": request.data.get("action_text", "Learn More"),
                "sender_name": request.data.get("sender_name"),
                "sender_role": request.data.get("sender_role"),
            }

            thread = threading.Thread(
                target=send_announcement_in_background,
                args=(instance.recipients, instance.subject, context),
            )
            thread.start()

            return success_response(
                data=AnnouncementSerializer(instance).data,
                message=f"Announcement created and emails are being sent to {len(recipient_emails)} users.",
                status_code=status.HTTP_201_CREATED,
            )
        return error_response(
            errors=serializer.errors,
            message="Please correct the errors below.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def put(self, request, *args, **kwargs):
        announcement_id = request.query_params.get("id")

        if not announcement_id:
            return error_response(
                message="Query parameter 'id' is required for update.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        try:
            announcement = Announcement.objects.get(pk=announcement_id)
        except (Announcement.DoesNotExist, ValueError):
            return error_response(
                message="Announcement not found.", status_code=status.HTTP_404_NOT_FOUND
            )

        serializer = AnnouncementSerializer(
            announcement, data=request.data, partial=True
        )
        if serializer.is_valid():
            serializer.save()
            return success_response(
                data=serializer.data,
                message="Announcement updated successfully.",
                status_code=status.HTTP_200_OK,
            )
        return error_response(
            errors=serializer.errors,
            message="Please correct the errors below.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def delete(self, request, *args, **kwargs):
        announcement_id = request.query_params.get("id")

        if not announcement_id:
            return error_response(
                message="Query parameter 'id' is required for deletion.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        try:
            announcement = Announcement.objects.get(pk=announcement_id)
        except (Announcement.DoesNotExist, ValueError):
            return error_response(
                message="Announcement not found.", status_code=status.HTTP_404_NOT_FOUND
            )

        announcement.delete()
        return success_response(
            message="Announcement deleted successfully.", status_code=status.HTTP_200_OK
        )
