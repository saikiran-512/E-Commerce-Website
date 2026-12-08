import csv
import datetime

from django.contrib import admin
from django.http import HttpResponse
from django.core.exceptions import PermissionDenied
from django.contrib import messages
from django.core.mail import EmailMessage
from django.shortcuts import get_object_or_404, render
from django.urls import path, reverse
from django.utils.html import format_html
from django.template.loader import render_to_string
from weasyprint import HTML

from .models import Order, OrderItem


@admin.action(description='Export selected orders to CSV')
def export_to_csv(modeladmin, request, queryset):
    opts = modeladmin.model._meta

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = (
        f'attachment; filename={opts.verbose_name}.csv'
    )

    writer = csv.writer(response)

    # Get all fields except many-to-many and reverse relationships
    fields = [
        field for field in opts.get_fields()
        if not field.many_to_many and not field.one_to_many
    ]

    # Write column headings
    writer.writerow([field.verbose_name for field in fields])

    # Write order data
    for obj in queryset:
        data_row = []

        for field in fields:
            value = getattr(obj, field.name)

            if isinstance(value, datetime.datetime):
                value = value.strftime('%d/%m/%Y')

            data_row.append(value)

        writer.writerow(data_row)

    return response

@admin.action(description='Email PDF invoices to selected paid orders')
def email_invoice(modeladmin, request, queryset):
    sent_count = 0
    skipped_count = 0

    for order in queryset:
        # Only email invoices for successfully paid orders
        if not order.paid:
            skipped_count += 1
            continue

        html = render_to_string(
            'orders/order/pdf.html',
            {
                'order': order,
                'items': order.items.select_related('product').all(),
            }
        )

        pdf = HTML(
            string=html,
            base_url=request.build_absolute_uri()
        ).write_pdf()

        email = EmailMessage(
            subject=f'Your woody invoice - Order #{order.id}',
            body=(
                f'Hello {order.first_name},\n\n'
                f'Thank you for shopping with Woodu!\n'
                f'Please find the invoice for Order #{order.id}'
                f'attached to this email.\n\n'
                f'Thank you!'
            ),
            to=[order.email],
        )

        email.attach(
            f'invoice_order_{order.id}.pdf',
            pdf,
            'application/pdf'
        )

        email.send(fail_silently=False)
        sent_count += 1

    if sent_count:
        messages.success(
            request,
            f'{sent_count} invoice email(s) sent successfully.'
        )

    if skipped_count:
        messages.warning(
            request,
            f'{skipped_count} unpaid order(s) were skipped.'
        )


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    raw_id_fields = ['product']


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = [
        'id',
        'first_name',
        'last_name',
        'email',
        'address',
        'postal_code',
        'city',
        'paid',
        'created',
        'updated',
        'view_details',
        'view_invoice',
    ]
    list_filter = ['paid', 'created', 'updated']
    inlines = [OrderItemInline]
    actions = [export_to_csv, email_invoice]

    def get_urls(self):
        urls = super().get_urls()

        custom_urls = [
            path(
                '<int:order_id>/detail/',
                self.admin_site.admin_view(self.order_detail),
                name='orders_order_detail'
            ),
            path(
                '<int:order_id>/invoice/',
                self.admin_site.admin_view(self.order_invoice),
                name='orders_order_invoice',
            ),
        ]

        return custom_urls + urls

    def order_detail(self, request, order_id):
        order = get_object_or_404(Order, id=order_id)

        if not self.has_view_permission(request, order):
            raise PermissionDenied

        context = {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': f'Order {order.id}',
            'order': order,
            'items': order.items.select_related('product').all(),
        }

        return render(
            request,
            'admin/orders/order/detail.html',
            context
        )

    def order_invoice(self, request, order_id):
        order = get_object_or_404(Order, id=order_id)

        if not self.has_view_permission(request, order):
            raise PermissionDenied

        html = render_to_string(
            'orders/order/pdf.html',
            {
                'order': order,
                'items': order.items.select_related('product').all(),
            }
        )

        pdf = HTML(
            string=html,
            base_url=request.build_absolute_uri()
        ).write_pdf()

        response = HttpResponse(
            pdf,
            content_type='application/pdf'
        )

        response['Content-Disposition'] = (
            f'attachment; filename="invoice_order_{order.id}.pdf"'
        )

        return response

    @admin.display(description='Order details')
    def view_details(self, obj):
        url = reverse(
            'admin:orders_order_detail',
            args=[obj.id]
        )
        return format_html('<a href="{}">View details</a>', url)

    @admin.display(description='Invoice PDF')
    def view_invoice(self, obj):
        url = reverse(
            'admin:orders_order_invoice',
            args=[obj.id]
        )

        return format_html(
            '<a href="{}">Download PDF</a>',
            url
        )