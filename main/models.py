from django.conf import settings
from django.db import models
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
import base64
import mimetypes

class UserProfile(models.Model):
    ROLE_CHOICES = [('regularUser', 'Regular user'), ('moderator', 'Moderator'), ('admin', 'Admin')]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='regularUser')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self): return f'{self.user.email} ({self.role})'

    @staticmethod
    def validate_email_for_role(email, role='regularUser'):
        if not email or not email.strip():
            raise ValidationError({'email': 'Email is required.'})
        validate_email(email)
        domain = email.rsplit('@', 1)[-1].lower()
        if role == 'regularUser' and domain not in {'sdu.edu.kz', 'stu.sdu.edu.kz'}:
            raise ValidationError({'email': 'Regular accounts require an SDU email domain.'})


class Item(models.Model):
    """
    Swap Item resource for UniSwap SDU platform.
    Allows students to list items, books, gadgets, or study materials for exchange.
    """
    CATEGORY_CHOICES = [
        ('books', 'Books'),
        ('electronics', 'Electronics'),
        ('clothing', 'Clothing'),
        ('services', 'Services'),
        ('other', 'Other'),
    ]
    SUBCATEGORY_CHOICES = {
        'books': [('textbooks', 'Textbooks'), ('fiction', 'Fiction'), ('nonfiction', 'Non-fiction'), ('notes', 'Notes & Study Materials')],
        'electronics': [('laptops', 'Laptops'), ('phones', 'Phones'), ('tablets', 'Tablets'), ('accessories', 'Accessories'), ('monitors', 'Monitors'), ('audio', 'Audio')],
        'clothing': [('clothing', 'Clothing'), ('shoes', 'Shoes'), ('bags', 'Bags'), ('merch', 'University Merch')],
        'services': [('tutoring', 'Tutoring'), ('design', 'Design'), ('technical_help', 'Technical Help'), ('other_services', 'Other Services')],
        'other': [],
    }
    CONDITION_CHOICES = [('new', 'New'), ('used', 'Used')]
    TYPE_CHOICES = [('Sale', 'Sale'), ('Swap', 'Swap'), ('Looking', 'Looking'), ('Free', 'Free')]
    STATUS_CHOICES = [
        ('pending', 'Pending Review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default='')
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='other', db_index=True)
    subcategory = models.CharField(max_length=50, blank=True, null=True)
    condition = models.CharField(max_length=10, choices=CONDITION_CHOICES, blank=True, null=True)
    contact = models.CharField(max_length=150, help_text="Telegram username or SDU student email")
    listing_type = models.CharField(max_length=10, choices=TYPE_CHOICES, default='Sale', db_index=True)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    image = models.ImageField(upload_to='items/%Y/%m/', null=True, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='items')
    wishlisted_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='wishlisted_items')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending', db_index=True)
    rejection_reason = models.TextField(blank=True, default='', help_text="Reason for rejection if status is 'rejected'")
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['is_available', '-created_at'], name='item_avail_created_idx'),
            models.Index(fields=['category', 'subcategory'], name='item_category_subcat_idx'),
            models.Index(fields=['condition'], name='item_condition_idx'),
        ]

    def to_dict(self):
        try:
            gallery = self.images.all()
            primary_image = gallery.filter(is_primary=True).first() or gallery.first()
            image_url = primary_image.data_url if primary_image else (self.image.url if self.image else None)
        except (OSError, ValueError):
            image_url = None
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'category': self.category,
            'category_display': self.get_category_display(),
            'subcategory': self.subcategory,
            'subcategory_display': dict(self.SUBCATEGORY_CHOICES.get(self.category, [])).get(self.subcategory, ''),
            'condition': self.condition,
            'condition_display': dict(self.CONDITION_CHOICES).get(self.condition, ''),
            'type': self.listing_type,
            'type_display': self.get_listing_type_display(),
            'price': str(self.price) if self.price is not None else None,
            'image_url': image_url,
            'status': self.status,
            'status_display': self.get_status_display(),
            'rejection_reason': self.rejection_reason,
            'is_available': self.is_available,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S') if hasattr(self, 'updated_at') else None,
        }

    def to_public_dict(self, reveal_contact=False):
        data = self.to_dict()
        if reveal_contact:
            data['contact'] = self.contact
        return data

    def __str__(self):
        return f"{self.title} ({self.get_category_display()})"

    def gallery_images(self):
        related = list(self.images.all())
        if related:
            return related
        return [self] if self.image else []

    @property
    def data_url(self):
        if not self.image:
            return ''
        mime = mimetypes.guess_type(self.image.name)[0] or 'application/octet-stream'
        return self.image.url


class ItemImage(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='items/%Y/%m/', blank=True)
    image_data = models.BinaryField(null=True, blank=True)
    image_mime_type = models.CharField(max_length=32, blank=True, default='')
    position = models.PositiveSmallIntegerField(default=0)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ['position', 'id']

    @property
    def data_url(self):
        if not self.image_data:
            return self.image.url if self.image else ''
        encoded = base64.b64encode(bytes(self.image_data)).decode('ascii')
        return f'data:{self.image_mime_type or "application/octet-stream"};base64,{encoded}'
