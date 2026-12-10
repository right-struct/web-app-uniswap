import json
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.contrib.auth import logout
from django.contrib.auth.views import LoginView
from django.contrib import messages
from django.contrib.messages import get_messages
from django.urls import reverse
from urllib.parse import urlencode
from django.db.models import Q
from django.db import transaction
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.images import get_image_dimensions
from django.core.validators import validate_image_file_extension
from .models import Item, ItemImage

def is_moderator(user):
    """Check if user has moderator or admin role."""
    if not user.is_authenticated:
        return False
    try:
        return user.profile.role in ('moderator', 'admin')
    except Exception:
        return False

def can_manage_item(user, item):
    if not user.is_authenticated: return False
    try: role = user.profile.role
    except Exception: role = None
    return item.owner_id == user.id or user.is_staff or user.is_superuser or role in ('moderator', 'admin')

def parse_price(value):
    from decimal import Decimal, InvalidOperation
    if not isinstance(value, (str, int, float, Decimal)) or isinstance(value, bool): raise ValueError('Price must be numeric.')
    raw = str(value).strip()
    if not raw: raise ValueError('Price is required.')
    try: price = Decimal(raw)
    except InvalidOperation: raise ValueError('Invalid price.')
    if not price.is_finite() or price < 0 or price > Decimal('9999999999.99') or price.as_tuple().exponent < -2: raise ValueError('Invalid price.')
    return price

# HTML Template Page Views

def index(request):
    return render(request, 'main/index.html')

def legal(request):
    return render(request, 'main/legal.html')

def help(request):
    return render(request, 'main/help.html')

def mail(request):
    return render(request, 'main/mail.html')

def search(request):
    return render(request, 'main/search.html', {'categories': Item.CATEGORY_CHOICES, 'subcategories': Item.SUBCATEGORY_CHOICES})

def catalog(request):
    return render(request, 'main/catalog.html', {'categories': Item.CATEGORY_CHOICES, 'subcategories': Item.SUBCATEGORY_CHOICES})

def item_detail(request, item_id):
    # Listings are public after approval; owners and moderators can preview them earlier.
    visible = Item.objects.filter(pk=item_id, is_available=True)
    if not is_moderator(request.user):
        if request.user.is_authenticated:
            visible = visible.filter(Q(status='approved') | Q(owner=request.user))
        else:
            visible = visible.filter(status='approved')
    item = get_object_or_404(visible)
    return render(request, 'main/item_detail.html', {'item': item, 'gallery': item.gallery_images(), 'can_view_contact': request.user.is_authenticated, 'can_manage': can_manage_item(request.user, item)})

@login_required
def edit_item(request, item_id):
    item = get_object_or_404(Item, pk=item_id)
    if not can_manage_item(request.user, item): return JsonResponse({'success':False,'error':'Permission denied.'}, status=403)
    # Only moderators can edit rejected items, owners can only edit pending/approved items
    if item.status == 'rejected' and not is_moderator(request.user):
        messages.error(request, 'Rejected listings cannot be edited. Please create a new listing.')
        return redirect('account')
    from .forms import ItemForm
    form = ItemForm(request.POST or None, request.FILES or None, instance=item)
    if request.method == 'POST' and form.is_valid():
        existing=list(item.images.all())
        keep_ids=request.POST.getlist('keep_image')
        legacy_keep='legacy' in keep_ids
        if item.image and not existing and legacy_keep:
            from django.core.files.base import ContentFile
            # Copy legacy image into gallery only after validation and within the transaction below.
            kept=[]
        else:
            valid_ids={str(photo.pk) for photo in existing}
            if any(value not in valid_ids for value in keep_ids): form.add_error('images','Invalid existing photo selection.')
            kept=[next(photo for photo in existing if str(photo.pk)==value) for value in keep_ids if value in valid_ids]
        uploads=form.cleaned_data['images']
        if len(kept)+len(uploads)>3: form.add_error('images','No more than 3 total photos are allowed.')
        if not form.errors:
            with transaction.atomic():
                item=form.save()
                if legacy_keep and item.image and not existing:
                    with item.image.open('rb') as legacy_file:
                        ItemImage.objects.create(item=item, image_data=legacy_file.read(), image_mime_type=item.image.file.content_type if hasattr(item.image.file, 'content_type') else 'image/jpeg', position=0, is_primary=True)
                    item.image.delete(save=False); item.save(update_fields=['image'])
                item.images.exclude(pk__in=[photo.pk for photo in kept]).delete()
                for pos,photo in enumerate(kept):
                    photo.position=pos; photo.is_primary=(pos==0); photo.save(update_fields=['position','is_primary'])
                for pos,file in enumerate(uploads,start=len(kept)): ItemImage.objects.create(item=item,image_data=file.read(),image_mime_type=file.content_type or 'application/octet-stream',position=pos,is_primary=(pos==0 and not kept))
            return redirect('item_detail', item_id=item.pk)
    return render(request, 'main/create_post.html', {'form': form, 'item': item, 'gallery': item.gallery_images()})

@login_required
@require_POST
def delete_item(request, item_id):
    item = get_object_or_404(Item, pk=item_id)
    if not can_manage_item(request.user, item): return JsonResponse({'success':False,'error':'Permission denied.'}, status=403)
    item.is_available = False
    item.save(update_fields=['is_available', 'updated_at'])
    return redirect('index')

def wishlist(request):
    if not request.user.is_authenticated:
        return redirect(f"{reverse('account')}?{urlencode({'next': request.get_full_path()})}")
    items = request.user.wishlisted_items.filter(is_available=True, status='approved').only(
        'id', 'title', 'description', 'category', 'subcategory', 'condition',
        'listing_type', 'price', 'image', 'created_at'
    )
    return render(request, 'main/wishlist.html', {'items': items})

@login_required
@require_POST
def wishlist_toggle(request, item_id):
    item = get_object_or_404(Item, pk=item_id, is_available=True, status='approved')
    if item.wishlisted_by.filter(pk=request.user.pk).exists():
        item.wishlisted_by.remove(request.user)
        messages.success(request, 'Listing removed from wishlist.')
    else:
        item.wishlisted_by.add(request.user)
        messages.success(request, 'Listing added to wishlist.')
    return redirect(request.POST.get('next') or 'wishlist')

def account(request):
    from .forms import EmailAuthenticationForm
    # Show all user's listings regardless of status
    if request.user.is_authenticated:
        listings = Item.objects.filter(owner=request.user, is_available=True).only(
            'id', 'title', 'description', 'category', 'subcategory', 'condition',
            'listing_type', 'price', 'image', 'status', 'created_at'
        )
    else:
        listings = Item.objects.none()
    return render(request, 'main/account.html', {'profile': getattr(request.user, 'profile', None) if request.user.is_authenticated else None, 'listings': listings, 'form': EmailAuthenticationForm(request), 'next': request.GET.get('next', '')})


@login_required
def create_post(request):
    from .forms import ItemForm
    form = ItemForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        item = form.save(commit=False)
        item.owner = request.user
        # New posts require moderation approval
        item.status = 'pending'
        item.save()
        for pos, uploaded in enumerate(form.cleaned_data.get('images', [])):
            ItemImage.objects.create(item=item, image_data=uploaded.read(), image_mime_type=uploaded.content_type or 'application/octet-stream', position=pos, is_primary=(pos == 0))
        messages.success(request, 'Your listing has been submitted for review. It will appear after moderator approval.')
        return redirect('account')
    return render(request, 'main/create_post.html', {'form': form})


@require_POST
def register(request):
    """Register a new SDU student account."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.hashers import check_password
    import re
    
    name = request.POST.get('name', '').strip()
    email = request.POST.get('email', '').strip().lower()
    password = request.POST.get('password', '')
    password2 = request.POST.get('password2', '')
    
    User = get_user_model()
    
    # Validation
    if not name or not email or not password:
        messages.error(request, 'All fields are required.')
        return redirect('account')
    
    if password != password2:
        messages.error(request, 'Passwords do not match.')
        return redirect('account')
    
    if len(password) < 8:
        messages.error(request, 'Password must be at least 8 characters.')
        return redirect('account')
    
    # Check if email is SDU email
    if not email.endswith('@sdu.edu.kz') and not email.endswith('@stu.sdu.edu.kz'):
        messages.error(request, 'Please use your SDU email address.')
        return redirect('account')
    
    if User.objects.filter(email__iexact=email).exists():
        messages.error(request, 'An account with this email already exists.')
        return redirect('account')
    
    # Create user
    parts = name.split(None, 1)
    first_name = parts[0] if parts else ''
    last_name = parts[1] if len(parts) > 1 else ''
    
    user = User.objects.create_user(
        username=email.split('@')[0],
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name
    )
    
    from django.contrib.auth import login
    login(request, user, backend='main.authentication.EmailBackend')
    
    messages.success(request, 'Account created successfully!')
    return redirect('index')



def api_items(request):
    if request.method == 'GET':
        query = request.GET.get('search', '').strip()
        category = request.GET.get('category', '').strip()
        listing_type = request.GET.get('type', '').strip()
        if listing_type and listing_type not in dict(Item.TYPE_CHOICES): return JsonResponse({'success':False,'error':'Invalid listing type.'}, status=400)
        subcategory = request.GET.get('subcategory', '').strip()
        condition = request.GET.get('condition', '').strip()
        minimum, maximum = request.GET.get('min_price', '').strip(), request.GET.get('max_price', '').strip()
        ordering = request.GET.get('ordering', '-created_at')

        # Only show approved items to regular users, moderators see all
        items = Item.objects.filter(is_available=True)
        if not is_moderator(request.user):
            items = items.filter(status='approved')
        
        items = items.defer('description')

        if query:
            items = items.filter(
                Q(title__icontains=query) | Q(description__icontains=query)
            )

        if category:
            if category not in dict(Item.CATEGORY_CHOICES):
                return JsonResponse({'success': False, 'error': 'Invalid category.'}, status=400)
            items = items.filter(category=category)
        if subcategory:
            if not category:
                category = next((key for key, values in Item.SUBCATEGORY_CHOICES.items() if subcategory in dict(values)), '')
            if subcategory not in dict(Item.SUBCATEGORY_CHOICES.get(category, [])):
                return JsonResponse({'success': False, 'error': 'Invalid subcategory.'}, status=400)
            items = items.filter(subcategory=subcategory)
        if condition:
            if condition not in dict(Item.CONDITION_CHOICES):
                return JsonResponse({'success': False, 'error': 'Invalid condition.'}, status=400)
            items = items.filter(condition=condition)
        from decimal import Decimal, InvalidOperation
        try:
            if minimum: items = items.filter(price__gte=Decimal(minimum))
            if maximum: items = items.filter(price__lte=Decimal(maximum))
        except (InvalidOperation, ValueError):
            return JsonResponse({'success': False, 'error': 'Invalid price range.'}, status=400)
        if listing_type in dict(Item.TYPE_CHOICES):
            items = items.filter(listing_type=listing_type)

        if ordering not in ('-created_at', 'created_at', 'price', '-price', 'title'):
            return JsonResponse({'success': False, 'error': 'Invalid ordering.'}, status=400)
        items = items.order_by(ordering)
        try: page = max(1, int(request.GET.get('page', '1')))
        except ValueError: return JsonResponse({'success': False, 'error': 'Invalid page.'}, status=400)
        from django.core.paginator import Paginator
        paginator = Paginator(items, 12)
        selected = paginator.get_page(page)
        data = [item.to_public_dict(request.user.is_authenticated) for item in selected]
        return JsonResponse({'success': True, 'count': paginator.count, 'items': data, 'page': selected.number, 'pages': paginator.num_pages}, status=200)

    elif request.method == 'POST':
        if not request.user.is_authenticated:
            return JsonResponse({'success': False, 'error': 'Authentication required.'}, status=401)
        try:
            # Support both JSON payload and regular form encoded data
            if request.content_type == 'application/json':
                body = json.loads(request.body.decode('utf-8'))
            else:
                body = request.POST

            if not isinstance(body, dict) and request.content_type == 'application/json': return JsonResponse({'success':False,'error':'JSON body must be an object.'}, status=400)
            def text_value(key, default=''):
                value=body.get(key, default)
                if not isinstance(value, str): raise ValueError(f'{key} must be text.')
                return value.strip()
            title=text_value('title'); description=text_value('description'); category=text_value('category','other'); contact=text_value('contact'); listing_type=text_value('type','Sale')
            subcategory=text_value('subcategory') or None; condition=text_value('condition') or None
            price=Decimal('0.00') if listing_type in ('Free','Swap') else parse_price(body.get('price'))
            from .forms import validate_item_image
            images=request.FILES.getlist('images') or request.FILES.getlist('image')
            if len(images)>3: return JsonResponse({'success':False,'error':'Upload no more than 3 images.'}, status=400)
            for uploaded in images: validate_item_image(uploaded)
            if not title:
                return JsonResponse({'success': False, 'error': 'Field "title" is required.'}, status=400)

            if not contact:
                return JsonResponse({'success': False, 'error': 'Field "contact" is required.'}, status=400)

            if listing_type not in dict(Item.TYPE_CHOICES):
                return JsonResponse({'success': False, 'error': 'Invalid listing type.'}, status=400)
            if category not in dict(Item.CATEGORY_CHOICES):
                return JsonResponse({'success': False, 'error': 'Invalid category.'}, status=400)
            if subcategory and subcategory not in dict(Item.SUBCATEGORY_CHOICES.get(category, [])):
                return JsonResponse({'success': False, 'error': 'Invalid subcategory.'}, status=400)
            if condition and condition not in dict(Item.CONDITION_CHOICES):
                return JsonResponse({'success': False, 'error': 'Invalid condition.'}, status=400)
            item = Item.objects.create(
                title=title,
                description=description,
                category=category,
                subcategory=subcategory,
                condition=condition,
                contact=contact,
                owner=request.user,
                listing_type=listing_type,
                price=price,
                status='pending',  # New items require moderation
                is_available=True
            )
            for pos, uploaded in enumerate(images): ItemImage.objects.create(item=item, image_data=uploaded.read(), image_mime_type=uploaded.content_type or 'application/octet-stream', position=pos, is_primary=(pos == 0))

            return JsonResponse({'success': True, 'item': item.to_dict()}, status=201)

        except (json.JSONDecodeError, ValueError, ValidationError) as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"API item creation error: {e}", exc_info=True)
            return JsonResponse({'success': False, 'error': str(e) or 'Invalid JSON body.'}, status=400)
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error creating item: {e}", exc_info=True)
            return JsonResponse({'success': False, 'error': 'Internal server error. Please try again.'}, status=500)

    else:
        return JsonResponse(
            {'success': False, 'error': f'Method {request.method} not allowed.'},
            status=405
        )


def api_item_detail(request, item_id):
    """
    HTTP API endpoint for a single UniSwap Item.
    - GET    /api/items/<id>/ : Retrieve single item details
    - DELETE /api/items/<id>/ : Mark item as unavailable
    """
    if request.method == 'GET':
        # Direct API lookups must follow the same visibility rules as the
        # public item page. Moderators can still inspect all listings.
        visible = Item.objects.filter(pk=item_id, is_available=True)
        if not is_moderator(request.user):
            if request.user.is_authenticated:
                visible = visible.filter(Q(status='approved') | Q(owner=request.user))
            else:
                visible = visible.filter(status='approved')
        item = get_object_or_404(visible)
        return JsonResponse({'success': True, 'item': item.to_public_dict(request.user.is_authenticated)}, status=200)

    elif request.method in ('PUT', 'PATCH'):
        item = get_object_or_404(Item, pk=item_id)
        if not request.user.is_authenticated:
            return JsonResponse({'success': False, 'error': 'Authentication required.'}, status=401)
        if not can_manage_item(request.user, item):
            return JsonResponse({'success': False, 'error': 'Permission denied.'}, status=403)
        try:
            body = json.loads(request.body.decode('utf-8'))
            if not isinstance(body, dict): raise ValueError('JSON body must be an object.')
            for key in ('title', 'description', 'contact'):
                if key in body:
                    if not isinstance(body[key], str): raise ValueError(f'{key} must be text.')
                    value=body[key].strip()
                    if key in ('title','contact') and not value: raise ValueError(f'{key} is required.')
                    setattr(item, key, value)
            if 'category' in body:
                if body['category'] not in dict(Item.CATEGORY_CHOICES): raise ValueError('Invalid category')
                item.category = body['category']
            if 'subcategory' in body:
                sub = body['subcategory'] or None
                if sub and sub not in dict(Item.SUBCATEGORY_CHOICES.get(item.category, [])): raise ValueError('Invalid subcategory')
                item.subcategory = sub
            if 'condition' in body:
                cond = body['condition'] or None
                if cond and cond not in dict(Item.CONDITION_CHOICES): raise ValueError('Invalid condition')
                item.condition = cond
            if 'type' in body:
                if body['type'] not in dict(Item.TYPE_CHOICES): raise ValueError('Invalid listing type')
                item.listing_type = body['type']
                if item.listing_type in ('Free', 'Swap'): item.price = Decimal('0.00')
            if 'price' in body:
                from decimal import Decimal, InvalidOperation
                item.price = Decimal('0.00') if item.listing_type in ('Free','Swap') else parse_price(body['price'])
            if request.FILES:
                from .forms import validate_item_image
                uploads=request.FILES.getlist('images')
                if item.images.count()+len(uploads)>3: raise ValueError('No more than 3 images are allowed.')
                for file in uploads: validate_item_image(file)
                for index,file in enumerate(uploads, item.images.count()): ItemImage.objects.create(item=item,image_data=file.read(),image_mime_type=file.content_type or 'application/octet-stream',position=index,is_primary=(index==0))
            item.save()
            return JsonResponse({'success': True, 'item': item.to_public_dict(True)})
        except (json.JSONDecodeError, ValueError, TypeError, ValidationError) as exc:
            return JsonResponse({'success': False, 'error': str(exc) or 'Invalid item data.'}, status=400)

    elif request.method == 'DELETE':
        item = get_object_or_404(Item, pk=item_id)
        if not request.user.is_authenticated:
            return JsonResponse({'success': False, 'error': 'Authentication required.'}, status=401)
        role = getattr(getattr(request.user, 'profile', None), 'role', None)
        if not can_manage_item(request.user, item):
            return JsonResponse({'success': False, 'error': 'Permission denied.'}, status=403)
        item.is_available = False
        item.save()
        return JsonResponse({'success': True, 'message': 'Item marked as swapped/unavailable.'}, status=200)

    else:
        return JsonResponse(
            {'success': False, 'error': f'Method {request.method} not allowed.'},
            status=405
        )


class UniSwapLoginView(LoginView):
    template_name = 'main/account.html'
    authentication_form = __import__('main.forms', fromlist=['EmailAuthenticationForm']).EmailAuthenticationForm


@require_POST
def logout_view(request):
    # Consume and clear messages from the authenticated session before logout.
    storage = get_messages(request)
    list(storage)
    logout(request)
    return redirect('account')


@login_required
def moderation_panel(request):
    """Moderation panel for moderators and admins to review pending listings."""
    if not is_moderator(request.user):
        messages.error(request, 'Access denied. Moderator privileges required.')
        return redirect('index')
    
    # Filter by status if provided
    status_filter = request.GET.get('status', 'pending')
    if status_filter not in dict(Item.STATUS_CHOICES):
        status_filter = 'pending'
    
    items = Item.objects.filter(is_available=True, status=status_filter).select_related('owner').order_by('-created_at')
    
    return render(request, 'main/moderation.html', {
        'items': items,
        'status_filter': status_filter,
        'status_choices': Item.STATUS_CHOICES,
    })


@login_required
@require_POST
def moderate_item(request, item_id):
    """Approve or reject a listing."""
    if not is_moderator(request.user):
        return JsonResponse({'success': False, 'error': 'Permission denied.'}, status=403)
    
    item = get_object_or_404(Item, pk=item_id)
    
    action = request.POST.get('action', '')
    rejection_reason = request.POST.get('rejection_reason', '').strip()
    
    if action == 'approve':
        item.status = 'approved'
        item.rejection_reason = ''
        item.save(update_fields=['status', 'rejection_reason', 'updated_at'])
        messages.success(request, f'Listing "{item.title}" has been approved.')
    elif action == 'reject':
        if not rejection_reason:
            return JsonResponse({'success': False, 'error': 'Rejection reason is required.'}, status=400)
        item.status = 'rejected'
        item.rejection_reason = rejection_reason
        item.save(update_fields=['status', 'rejection_reason', 'updated_at'])
        messages.success(request, f'Listing "{item.title}" has been rejected.')
    else:
        return JsonResponse({'success': False, 'error': 'Invalid action.'}, status=400)
    
    # Redirect back to moderation panel
    next_url = request.POST.get('next', reverse('moderation'))
    return redirect(next_url)
