from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_image_file_extension
from PIL import Image as PillowImage
from decimal import Decimal, InvalidOperation
from .models import Item
from django.contrib.auth import get_user_model
from django.core.validators import validate_email
from django.core.exceptions import ValidationError


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(label='Email', widget=forms.EmailInput(attrs={'autocomplete': 'email'}))

    def clean(self):
        email = self.data.get(self.add_prefix('username'), '').strip().lower()[:254]
        ip = self.request.META.get('REMOTE_ADDR', 'unknown')
        keys = [f'auth-attempt:email:{email}', f'auth-attempt:ip:{ip}']
        if any(cache.get(key, 0) >= limit for key, limit in zip(keys, (10, 30))):
            raise ValidationError('Too many sign-in attempts. Please try again later.')
        result = super().clean()
        if not self.get_user():
            for key in keys:
                try:
                    cache.add(key, 0, timeout=900)
                    cache.incr(key)
                except ValueError:
                    cache.set(key, 1, timeout=900)
        else:
            for key in keys:
                cache.delete(key)
        return result


def validate_sdu_email(value):
    validate_email(value)
    domain = value.rsplit('@', 1)[-1].lower()
    if domain not in {'sdu.edu.kz', 'stu.sdu.edu.kz'}:
        raise ValidationError('Use an @sdu.edu.kz or @stu.sdu.edu.kz address.')


class ManagedUserForm(forms.ModelForm):
    email = forms.EmailField(required=True, validators=[validate_sdu_email])

    class Meta:
        model = get_user_model()
        fields = '__all__'

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        duplicates = get_user_model().objects.filter(email__iexact=email)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError('A user with this email already exists.')
        return email

    def clean(self):
        data = super().clean()
        email = data.get('email')
        if email:
            email = email.strip().lower()
            data['email'] = email
            validate_sdu_email(email)
        return data


class ItemForm(forms.ModelForm):
    class MultiFileInput(forms.ClearableFileInput):
        """Custom widget that supports multiple file uploads."""
        allow_multiple_selected = True
        template_name = 'django/forms/widgets/clearable_file_input.html'
        
        def __init__(self, attrs=None):
            attrs = {**(attrs or {}), 'multiple': True, 'accept': 'image/jpeg,image/png,image/webp'}
            super().__init__(attrs=attrs)

    class MultiFileField(forms.FileField):
        """Validate all files returned by a multi-file input."""
        def clean(self, data, initial=None):
            if not data:
                return []
            if not isinstance(data, (list, tuple)):
                data = [data]
            return [super(ItemForm.MultiFileField, self).clean(file, initial) for file in data]

    images = MultiFileField(
        required=False, 
        widget=MultiFileInput(),
        label='Photos (up to 3)'
    )
    subcategory = forms.ChoiceField(required=False)
    
    class Meta:
        model = Item
        fields = ('title', 'description', 'category', 'subcategory', 'condition', 'listing_type', 'price', 'contact')
        widgets = {'description': forms.Textarea(attrs={'rows': 5})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Render the complete option set so the browser can switch choices
        # immediately when the category changes. clean() still enforces the
        # selected category's allowed subcategories on submission.
        self.fields['subcategory'].choices = [('', 'Select a subcategory')] + [
            choice for choices in Item.SUBCATEGORY_CHOICES.values() for choice in choices
        ]
        self.fields['price'].required = True
        self.fields['price'].min_value = 0

    def clean_price(self):
        listing_type = self.data.get(self.add_prefix('listing_type'), self.instance.listing_type or 'Sale')
        if listing_type in ('Free', 'Swap'): return Decimal('0.00')
        raw = self.data.get(self.add_prefix('price'), '')
        if not str(raw).strip(): raise ValidationError('Price is required.')
        try: value = Decimal(str(raw).strip())
        except InvalidOperation: raise ValidationError('Enter a valid price.')
        if not value.is_finite() or value < 0 or value > Decimal('9999999999.99') or value.as_tuple().exponent < -2: raise ValidationError('Invalid price.')
        return value

    def clean_images(self):
        files = self.files.getlist('images')
        if len(files) > 3: raise ValidationError('Upload no more than 3 images.')
        for file in files: validate_item_image(file)
        return files

    def clean_title(self):
        value = self.cleaned_data['title'].strip()
        if not value: raise ValidationError('Title is required.')
        return value

    def clean_contact(self):
        value = self.cleaned_data['contact'].strip()
        if not value: raise ValidationError('Contact is required.')
        return value

    def clean(self):
        data = super().clean()
        category, subcategory = data.get('category'), data.get('subcategory')
        if subcategory and subcategory not in dict(Item.SUBCATEGORY_CHOICES.get(category, [])):
            self.add_error('subcategory', 'Choose a subcategory for the selected category.')
        data['subcategory'] = subcategory or None
        return data

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if image:
            if image.size > 5 * 1024 * 1024:
                raise ValidationError('Image must be 5 MB or smaller.')
            validate_image_file_extension(image)
            try:
                image.image.verify()
            except (OSError, ValueError):
                raise ValidationError('Upload a valid image file.')
        return image


def validate_item_image(file):
    if file.size > 5 * 1024 * 1024: raise ValidationError('Each image must be 5 MB or smaller.')
    validate_image_file_extension(file)
    try:
        with PillowImage.open(file) as image:
            if image.format not in {'JPEG', 'PNG', 'WEBP'}: raise ValidationError('Use JPEG, PNG, or WebP images.')
            image.verify()
    except (OSError, ValueError): raise ValidationError('Upload a valid image file.')
    finally: file.seek(0)
