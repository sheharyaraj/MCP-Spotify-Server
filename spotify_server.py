#!/usr/bin/env python3
"""
Spotify MCP Server - Manages Spotify playlists through MCP protocol
"""

import asyncio
import json
import sys
from typing import Any, Dict, List, Optional
import spotipy
from spotipy.oauth2 import SpotifyOAuth
import mcp.server.stdio
import mcp.types as types
from mcp.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions


class SpotifyMCPServer:
    def __init__(self):
        self.app = Server("spotify-mcp-server")
        self.spotify: Optional[spotipy.Spotify] = None
        self.setup_handlers()
    
    def setup_handlers(self):
        @self.app.list_tools()
        async def handle_list_tools() -> list[types.Tool]:
            """List available Spotify tools"""
            return [
                types.Tool(
                    name="create_playlist",
                    description="Create a new Spotify playlist",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "name": {
                                "type": "string",
                                "description": "Name of the playlist"
                            },
                            "description": {
                                "type": "string",
                                "description": "Description of the playlist"
                            },
                            "public": {
                                "type": "boolean",
                                "description": "Whether the playlist should be public",
                                "default": True
                            }
                        },
                        "required": ["name"]
                    }
                ),
                types.Tool(
                    name="add_songs_to_playlist",
                    description="Add songs to an existing playlist",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "playlist_id": {
                                "type": "string",
                                "description": "Spotify playlist ID"
                            },
                            "songs": {
                                "type": "array",
                                "items": {
                                    "type": "string"
                                },
                                "description": "List of song names or 'artist - song' format"
                            }
                        },
                        "required": ["playlist_id", "songs"]
                    }
                ),
                types.Tool(
                    name="search_songs",
                    description="Search for songs on Spotify",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Search query (song name, artist, etc.)"
                            },
                            "limit": {
                                "type": "integer",
                                "description": "Number of results to return",
                                "default": 10
                            }
                        },
                        "required": ["query"]
                    }
                ),
                types.Tool(
                    name="get_user_playlists",
                    description="Get user's Spotify playlists",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "limit": {
                                "type": "integer",
                                "description": "Number of playlists to return",
                                "default": 20
                            }
                        }
                    }
                )
            ]
        
        @self.app.call_tool()
        async def handle_call_tool(name: str, arguments: dict) -> list[types.TextContent]:
            """Handle tool calls"""
            if not self.spotify:
                await self._initialize_spotify()
            
            try:
                if name == "create_playlist":
                    return await self._create_playlist(arguments)
                elif name == "add_songs_to_playlist":
                    return await self._add_songs_to_playlist(arguments)
                elif name == "search_songs":
                    return await self._search_songs(arguments)
                elif name == "get_user_playlists":
                    return await self._get_user_playlists(arguments)
                else:
                    raise ValueError(f"Unknown tool: {name}")
            except Exception as e:
                return [types.TextContent(
                    type="text",
                    text=f"Error executing {name}: {str(e)}"
                )]
    
    async def _initialize_spotify(self):
        """Initialize Spotify client with OAuth"""
        scope = "playlist-modify-public playlist-modify-private playlist-read-private"
        
        # These should be set as environment variables
        client_id = os.getenv("SPOTIFY_CLIENT_ID")
        client_secret = os.getenv("SPOTIFY_CLIENT_SECRET")
        redirect_uri = os.getenv("SPOTIFY_REDIRECT_URI", "http://localhost:8888/callback")
        
        if not client_id or not client_secret:
            raise ValueError("Spotify credentials not found. Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET environment variables.")
        
        auth_manager = SpotifyOAuth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            scope=scope
        )
        
        self.spotify = spotipy.Spotify(auth_manager=auth_manager)
    
    async def _create_playlist(self, arguments: dict) -> list[types.TextContent]:
        """Create a new playlist"""
        user = self.spotify.current_user()
        playlist = self.spotify.user_playlist_create(
            user=user['id'],
            name=arguments['name'],
            public=arguments.get('public', True),
            description=arguments.get('description', '')
        )
        
        return [types.TextContent(
            type="text",
            text=f"Created playlist '{playlist['name']}' with ID: {playlist['id']}\nURL: {playlist['external_urls']['spotify']}"
        )]
    
    async def _add_songs_to_playlist(self, arguments: dict) -> list[types.TextContent]:
        """Add songs to a playlist"""
        playlist_id = arguments['playlist_id']
        songs = arguments['songs']
        
        track_uris = []
        not_found = []
        
        for song in songs:
            # Search for the song
            results = self.spotify.search(q=song, type='track', limit=1)
            if results['tracks']['items']:
                track_uris.append(results['tracks']['items'][0]['uri'])
            else:
                not_found.append(song)
        
        if track_uris:
            self.spotify.playlist_add_items(playlist_id, track_uris)
        
        response = f"Added {len(track_uris)} songs to playlist."
        if not_found:
            response += f"\nCouldn't find: {', '.join(not_found)}"
        
        return [types.TextContent(type="text", text=response)]
    
    async def _search_songs(self, arguments: dict) -> list[types.TextContent]:
        """Search for songs"""
        query = arguments['query']
        limit = arguments.get('limit', 10)
        
        results = self.spotify.search(q=query, type='track', limit=limit)
        tracks = results['tracks']['items']
        
        if not tracks:
            return [types.TextContent(type="text", text="No songs found.")]
        
        response = "Search results:\n"
        for i, track in enumerate(tracks, 1):
            artists = ', '.join([artist['name'] for artist in track['artists']])
            response += f"{i}. {track['name']} by {artists}\n"
            response += f"   ID: {track['id']}\n"
        
        return [types.TextContent(type="text", text=response)]
    
    async def _get_user_playlists(self, arguments: dict) -> list[types.TextContent]:
        """Get user's playlists"""
        limit = arguments.get('limit', 20)
        
        playlists = self.spotify.current_user_playlists(limit=limit)
        
        if not playlists['items']:
            return [types.TextContent(type="text", text="No playlists found.")]
        
        response = "Your playlists:\n"
        for playlist in playlists['items']:
            response += f"- {playlist['name']} (ID: {playlist['id']})\n"
            response += f"  Tracks: {playlist['tracks']['total']}\n"
        
        return [types.TextContent(type="text", text=response)]

    async def run(self):
        """Run the MCP server"""
        async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
            await self.app.run(
                read_stream,
                write_stream,
                InitializationOptions(
                    server_name="spotify-mcp-server",
                    server_version="0.1.0",
                    capabilities=self.app.get_capabilities(
                        notification_options=NotificationOptions(),
                        experimental_capabilities={},
                    ),
                ),
            )


if __name__ == "__main__":
    import os
    server = SpotifyMCPServer()
    asyncio.run(server.run())