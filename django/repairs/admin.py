from django.contrib import admin

from .models import Category, Comment, RepairRequest


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name']
    search_fields = ['name']


class CommentInline(admin.TabularInline):
    """Комментарии прямо на странице заявки."""
    model = Comment
    extra = 0


@admin.register(RepairRequest)
class RepairRequestAdmin(admin.ModelAdmin):
    list_display = ['id', 'device', 'title', 'category', 'client', 'master', 'status', 'cost', 'created_at']
    list_display_links = ['id', 'device']
    list_filter = ['status', 'category', 'master', 'created_at']
    search_fields = ['device', 'title', 'description', 'client__username']
    list_select_related = ['category', 'client', 'master']
    readonly_fields = ['created_at', 'updated_at']
    inlines = [CommentInline]


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ['repair_request', 'author', 'text', 'created_at']
    list_filter = ['created_at']
    search_fields = ['text', 'author__username']
