from rest_framework import serializers

from .models import Post, PostComment


class PostInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=180)
    excerpt = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=280,
    )
    body = serializers.CharField()
    country = serializers.ChoiceField(
        choices=Post._meta.get_field("country").choices,
        required=False,
        allow_blank=True,
    )
    status = serializers.ChoiceField(
        choices=Post.Status.choices,
        required=False,
        default=Post.Status.PUBLISHED,
    )
    category = serializers.CharField(required=False, allow_blank=True)
    tags = serializers.ListField(
        child=serializers.CharField(max_length=50),
        required=False,
    )
    meta_description = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=160,
    )
    canonical_url = serializers.URLField(required=False, allow_blank=True)

    def validate_body(self, value):
        status = self.initial_data.get("status", Post.Status.PUBLISHED)
        if status == Post.Status.DRAFT:
            return value
        word_count = len(value.split())
        if word_count < 500:
            raise serializers.ValidationError(
                "Your story must be at least 500 words. "
                f"It currently has {word_count}."
            )
        return value


class PostResponseSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="author.username", read_only=True)
    author_id = serializers.IntegerField(read_only=True)
    word_count = serializers.IntegerField(read_only=True)
    like_count = serializers.IntegerField(read_only=True)
    comment_count = serializers.IntegerField(read_only=True)
    is_liked = serializers.BooleanField(read_only=True)
    bookmark_count = serializers.IntegerField(read_only=True)
    is_bookmarked = serializers.BooleanField(read_only=True)
    category = serializers.CharField(
        source="category.name",
        read_only=True,
        allow_null=True,
    )
    tags = serializers.SlugRelatedField(
        many=True,
        read_only=True,
        slug_field="name",
    )
    reading_time = serializers.SerializerMethodField()
    country = serializers.CharField(source="country.name", read_only=True, allow_blank=True)

    def get_reading_time(self, obj) -> int:
        return max(1, (obj.word_count + 199) // 200)

    class Meta:
        model = Post
        fields = (
            "id",
            "title",
            "excerpt",
            "body",
            "author",
            "author_id",
            "created_at",
            "updated_at",
            "word_count",
            "like_count",
            "comment_count",
            "is_liked",
            "bookmark_count",
            "is_bookmarked",
            "status",
            "category",
            "country",
            "tags",
            "featured_image",
            "meta_description",
            "canonical_url",
            "reading_time",
        )
        read_only_fields = fields


class CommentInputSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=2000)
    parent_id = serializers.IntegerField(required=False, allow_null=True)


class CommentResponseSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="author.username", read_only=True)
    author_id = serializers.IntegerField(read_only=True)
    parent_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = PostComment
        fields = ("id", "body", "author", "author_id", "parent_id", "created_at")
        read_only_fields = fields


class PostPageResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = PostResponseSerializer(many=True)


class APIErrorSerializer(serializers.Serializer):
    error = serializers.CharField()
    errors = serializers.DictField(required=False)
    fields = serializers.ListField(
        child=serializers.CharField(),
        required=False,
    )


class AuthTokenResponseSerializer(serializers.Serializer):
    token = serializers.CharField()


class BookmarkResponseSerializer(serializers.Serializer):
    bookmarked = serializers.BooleanField()
    bookmark_count = serializers.IntegerField()
